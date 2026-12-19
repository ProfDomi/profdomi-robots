"""Vidéos des leçons (ordre n° 41) : ordre de la classe, durées, parties, sortie immédiate, erreurs, vraie vidéo."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from video import fabriquer as fab
from video import montage
from video.sequence import resume, sequence

ICI = Path(__file__).resolve().parent
EXEMPLE = json.loads((ICI / "sequence_exemple.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Ordre identique à classroomSequence


def test_ordre_identique_a_classroom_sequence():
    # Le même fichier est vérifié par les tests du site, avec la fonction du site (copie gardée à l’identique).
    assert resume(sequence(EXEMPLE["entree"])) == EXEMPLE["attendu"]


def test_texte_sans_symboles_et_titres_de_parties():
    textes = [e.text for e in sequence(EXEMPLE["entree"])]
    assert "Objectifs de la leçon. Savoir rédiger une dissertation." in textes
    assert "Première partie : Comprendre le sujet" in textes
    assert not any("**" in t or "*BAC*" in t for t in textes)


# ---------------------------------------------------------------- Durées sans son


@pytest.mark.parametrize("texte,attendu", [
    ("", 3.0), ("Deux mots", 3.0), ("un deux trois quatre cinq six sept", 3.0),
    ("un deux trois quatre cinq six sept huit", 3.2), (" ".join(["mot"] * 25), 10.0), ("Exemple : ? ! —", 3.0),
])
def test_duree_sans_son(texte, attendu):
    assert montage.duree_sans_son(texte) == attendu


# ---------------------------------------------------------------- Parties de 45 Mo au plus (simulé)


def _m(n: int, mo: float, section: bool) -> montage.Morceau:
    return montage.Morceau(Path(f"{n}.mp4"), int(mo * 1024 * 1024), section)


def test_decoupage_entre_deux_sections():
    # 4 sections de 3 étapes de 5 Mo (15 Mo chacune) : 45 Mo au plus → 2 parties, coupées sur une section.
    morceaux = [_m(i, 5, i % 3 == 0) for i in range(12)]
    parts = montage.parties(morceaux)
    assert [len(p) for p in parts] == [6, 6]
    assert all(p[0].debut_section for p in parts)
    assert all(sum(m.taille for m in p) <= montage.PARTIE_MAX for p in parts)


def test_petite_lecon_une_seule_partie():
    assert len(montage.parties([_m(i, 0.3, i == 0) for i in range(40)])) == 1


def test_section_enorme_coupee_entre_deux_etapes():
    morceaux = [_m(0, 20, True), _m(1, 20, False), _m(2, 20, False), _m(3, 2, True)]
    parts = montage.parties(morceaux)
    assert all(sum(m.taille for m in p) <= montage.PARTIE_MAX for p in parts)
    assert [m.chemin.name for p in parts for m in p] == ["0.mp4", "1.mp4", "2.mp4", "3.mp4"]  # rien de perdu, dans l'ordre


# ---------------------------------------------------------------- Fausse base


class FausseBase:
    def __init__(self, tables: dict[str, list[dict[str, Any]]] | None = None, fichiers: dict[str, bytes] | None = None, prochain: list[dict[str, Any]] | None = None, expirees: list[dict[str, Any]] | None = None):
        self.tables = tables or {}
        self.fichiers = fichiers or {}
        self.prochain = prochain or []
        self.expirees = expirees or []
        self.appels: list[tuple[str, Any]] = []
        self.envoyes: dict[str, bytes] = {}
        self.effaces: list[str] = []

    def rpc(self, nom: str, args: dict[str, Any]) -> Any:
        self.appels.append((nom, args))
        if nom == "video_export_expire":
            return self.expirees
        if nom == "video_export_next":
            return self.prochain
        return None

    def lire(self, table: str, select: str, filtres: dict[str, str] | None = None) -> list[dict[str, Any]]:
        self.appels.append(("lire", table))
        rows = self.tables.get(table, [])
        for k, v in (filtres or {}).items():
            if k == "limit":
                continue
            if v.startswith("eq."):
                rows = [r for r in rows if str(r.get(k)) == v[3:]]
            elif v.startswith("in.("):
                ok = v[4:-1].split(",")
                rows = [r for r in rows if str(r.get(k)) in ok]
        return rows

    def lire_parmi(self, table: str, select: str, colonne: str, valeurs: list[str]) -> list[dict[str, Any]]:
        return [r for r in self.tables.get(table, []) if r.get(colonne) in valeurs]

    def telecharger(self, bucket: str, chemin: str) -> bytes:
        self.appels.append(("telecharger", f"{bucket}/{chemin}"))
        if f"{bucket}/{chemin}" not in self.fichiers:
            raise RuntimeError("Objet introuvable (404)")
        return self.fichiers[f"{bucket}/{chemin}"]

    def televerser(self, bucket: str, chemin: str, contenu: bytes, type_mime: str) -> None:
        assert type_mime == "video/mp4"
        self.envoyes[f"{bucket}/{chemin}"] = contenu

    def effacer(self, bucket: str, chemins: list[str]) -> None:
        self.effaces += [f"{bucket}/{c}" for c in chemins]


def _lecon(avec_son: str | None = None) -> dict[str, list[dict[str, Any]]]:
    son = {"audio_key": avec_son, "audio_text_hash": "h" if avec_son else None}
    return {
        "lesson_versions": [{"id": "v2", "lesson_id": "l1", "title": "La dissertation", "objectives": None, "learning_situation": None, "situation_instruction": None}],
        "lessons": [{"id": "l1", "number": 1, "title": "La dissertation", "theme_id": "t1"}],
        "themes": [{"id": "t1", "competency_id": "c1"}],
        "competencies": [{"id": "c1", "subject_id": "s1", "class_id": "k1"}],
        "subjects": [{"id": "s1", "name": "Philosophie"}],
        "classes": [{"id": "k1", "name": "Terminale"}],
        "ai_professors": [{"id": "pB", "name": "M. Beta", "portrait_key": None, "subject_id": "s1"}],
        "lesson_sections": [{"id": "s-1", "version_id": "v2", "parent_id": None, "code": "I", "title": "Lire le sujet", "level": 1, "sort_order": 1, "audio_key": None, "audio_text_hash": None}],
        "lesson_sentences": [{"id": "p1", "section_id": "s-1", "sort_order": 1, "text": "Lis le sujet deux fois.", "is_essential": True, **son}],
        "lesson_examples": [], "exercises": [], "lesson_version_clips": [],
    }


JOB = {"id": "e-1", "lesson_id": "l1", "version_id": "v2", "requested_by": "u-charles", "status": "en_cours"}


# ---------------------------------------------------------------- Sortie immédiate


def test_sortie_immediate_quand_il_n_y_a_rien_a_faire():
    base = FausseBase()
    journal: list[str] = []
    assert fab.executer(base, verifier=True, journal=journal.append) == 1
    assert fab.executer(base, journal=journal.append) == 0
    noms = [a[0] for a in base.appels]
    assert noms.count("video_export_expire") == 2 and "telecharger" not in noms and "video_export_done" not in noms
    # Ordre n° 92 : sans demande, le passage dit qu'il n'y a ni vidéo de leçon, ni vidéo publicitaire.
    assert journal == ["Rien à fabriquer.", "Aucune vidéo de leçon à fabriquer.", "Aucune vidéo publicitaire à fabriquer."]


def test_expiration_efface_les_fichiers():
    base = FausseBase(expirees=[{"id": "e-9", "storage_keys": ["u1/e-9-1.mp4", "u1/e-9-2.mp4"]}])
    fab.executer(base, verifier=True, journal=lambda _: None)
    assert base.effaces == ["exports/u1/e-9-1.mp4", "exports/u1/e-9-2.mp4"]


# ---------------------------------------------------------------- Erreur : un son manque


def test_son_manquant_video_export_done_avec_erreur(tmp_path):
    base = FausseBase(_lecon(avec_son="v2/p1.mp3"), fichiers={}, prochain=[JOB])
    journal: list[str] = []
    assert fab.executer(base, journal=journal.append) == 0  # ne fait jamais échouer le workflow
    done = [a for a in base.appels if a[0] == "video_export_done"]
    assert len(done) == 1 and done[0][1]["p_id"] == "e-1" and done[0][1]["p_error"] == fab.MSG_SON and done[0][1]["p_keys"] == []
    assert not base.envoyes
    # Rien de technique ni de secret dans le message ou le journal.
    for t in [done[0][1]["p_error"], *journal]:
        assert "404" not in t and "Traceback" not in t and "http" not in t


# ---------------------------------------------------------------- Une vraie petite vidéo (3 étapes)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg absent")
def test_vraie_video_de_trois_etapes(tmp_path):
    # Un vrai son de 2,4 s pour la phrase (sinusoïde fabriquée par ffmpeg).
    son = tmp_path / "p1.mp3"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2.4", "-ac", "1", str(son)], check=True)
    base = FausseBase(_lecon(avec_son="v2/p1.mp3"), fichiers={"lecons-audio/v2/p1.mp3": son.read_bytes()}, prochain=[JOB])
    debut = time.monotonic()
    r = fab.fabriquer(base, JOB, tmp_path, journal=lambda _: None)
    duree_fab = time.monotonic() - debut
    # Étapes : titre (sans son : 3 s), titre de partie (3 s), phrase (2,4 s → 3 s), fin (3 s).
    assert r["keys"] == ["u-charles/e-1-1.mp4"] and r["duree"] == 12
    fichier = tmp_path / "verif.mp4"
    fichier.write_bytes(base.envoyes["exports/u-charles/e-1-1.mp4"])
    sortie = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,width,height,channels,sample_rate", "-of", "json", str(fichier)], capture_output=True, text=True, check=True)
    info = json.loads(sortie.stdout)
    assert abs(float(info["format"]["duration"]) - 12) < 0.6
    flux = {s["codec_name"]: s for s in info["streams"]}
    assert flux["h264"]["width"] == 1280 and flux["h264"]["height"] == 720
    assert flux["aac"]["channels"] == 1
    done = [a[1] for a in base.appels if a[0] == "video_export_done"][0]
    assert done["p_error"] is None and done["p_duration"] == 12 and done["p_size"] == len(base.envoyes["exports/u-charles/e-1-1.mp4"])
    print(f"\nFabrication de la vidéo de test : {duree_fab:.1f} s, {r['taille'] // 1024} Ko")
