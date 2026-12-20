"""Ordre n° 98 (base n° 79) — les textes d'étude dans la vidéo : place dans la séquence, pages numérotées, rythme."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from video import fabriquer as fab, textes
from video.sequence import LISEZ, resume, sequence
from video.tests.test_video import FausseBase, JOB, _lecon

FR = "\n".join(f"Ligne {i} du texte, assez simple à lire." for i in range(1, 6)) + "\n\n" + "\n".join(f"Ligne {i} après le paragraphe." for i in range(6, 24))
EN = "The river flows under the bridge,\nand the boats glide without a sound.\n\nA child runs to school,\nholding his notebook close."


def _t(**k):
    return {"id": "t1", "section_id": "s", "sort_order": 1, "title": "Le matin", "author": "Auteur", "work": "Œuvre", "text_date": "1999",
            "text": FR, "lang": None, "read_aloud": True, "line_numbers": True, "audio_key": None, "audio_text_hash": None, **k}


def _entree(*textes_):
    return {"lesson": {"number": 1, "title": "Le texte"}, "sections": [{"id": "s", "parent_id": None, "code": "I", "title": "Lire", "level": 1, "sort_order": 1}],
            "sentences": [{"id": "p1", "section_id": "s", "sort_order": 1, "text": "Voici le texte."}, {"id": "p2", "section_id": "s", "sort_order": 2, "text": "Que retenir ?"}],
            "figures": [{"id": "f", "section_id": "s", "sort_order": 1, "image_key": "v/c.webp", "caption": "Une image", "spoken_text": "Une image."}],
            "texts": list(textes_)}


# ---------------------------------------------------------------- Place dans la séquence (comme interleaveParts du site)


def test_ordre_dans_la_sequence():
    etapes = resume(sequence(_entree(_t(), _t(id="t0", sort_order=0), _t(id="t2", sort_order=5))))
    assert [(e["kind"], e["id"]) for e in etapes][1:8] == [
        ("section", "s"), ("texte", "t0"), ("sentence", "p1"), ("figure", "f"), ("texte", "t1"), ("sentence", "p2"), ("texte", "t2"),
    ]
    assert all(e["text"] == LISEZ == "Lisez attentivement le texte." for e in etapes if e["kind"] == "texte")


def test_son_seulement_si_lecture_demandee():
    avec = _t(audio_key="L/v/texte-t1-a.mp3", audio_text_hash="h")
    (e,) = [x for x in sequence(_entree(avec)) if x.kind == "texte"]
    assert e.key == "L/v/texte-t1-a.mp3"
    (e,) = [x for x in sequence(_entree({**avec, "read_aloud": False})) if x.kind == "texte"]
    assert e.key is None  # comme studyTextSound : pas de lecture demandée, pas de son
    (e,) = [x for x in sequence(_entree({**avec, "audio_text_hash": None})) if x.kind == "texte"]
    assert e.key is None
    assert [x.kind for x in sequence(_entree())].count("texte") == 0  # sans textes : la séquence d'avant


# ---------------------------------------------------------------- Pages lisibles, numéros comme le site


def test_pages_et_numeros_de_ligne():
    pages = textes.paginer(FR)
    assert len(pages) >= 2
    numeros = [n for p in pages for n in p.numeros]
    assert numeros == list(range(1, 24))  # la ligne vide n'est pas comptée, aucune ligne perdue
    for p in pages:
        assert not p.rangs[0].vide  # jamais de ligne vide en haut d'une page
        assert len(p.rangs) <= textes.zone_texte()[1]
    assert sum(p.paragraphes for p in pages) == 1


def test_image_de_page():
    t = _t()
    pages = textes.pages_du_texte(t, None)
    im = textes.image_page(t, pages[0], 1, len(pages), "ProfDomi — Français", False)
    assert im.size == (1280, 720)
    assert textes.references(t) == "Auteur, Œuvre, 1999"
    assert textes.references({"author": " ", "work": "Œuvre"}) == "Œuvre"


# ---------------------------------------------------------------- Rythme : synchronisé avec la lecture, sinon 15 s / 10 lignes


def test_sans_lecture_15_s_par_bloc_de_10_lignes():
    pages = textes.pages_du_texte(_t(), None)  # 23 lignes : 3 blocs de 10 lignes → 45 s
    assert sum(p.duree for p in pages) == pytest.approx(45, abs=2)
    court = textes.pages_du_texte(_t(text=EN), None)
    assert [p.duree for p in court] == [15]


def test_avec_lecture_pages_au_rythme_du_son():
    pages = textes.pages_du_texte(_t(), 61.3)
    assert sum(p.duree for p in pages) == 62  # tout le son, arrondi à la seconde
    assert pages[0].debut == 0
    for a, b in zip(pages, pages[1:]):
        assert b.debut == a.debut + a.duree  # le son est coupé aux bornes des pages : image et voix ensemble
    # Chaque page reçoit une part proportionnelle à ce qu'elle a à dire (pages pleines : durées proches).
    pleines = [p for p in pages if p.caracteres > 200]
    if len(pleines) >= 2:
        ratios = [p.duree / p.caracteres for p in pleines]
        assert max(ratios) / min(ratios) < 1.5
    assert all(p.duree >= 1 for p in textes.pages_du_texte(_t(), 1.2))


# ---------------------------------------------------------------- Vraie vidéo (ffmpeg)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg absent")
@pytest.mark.parametrize("avec_son", [True, False])
def test_vraie_video_avec_un_texte(tmp_path, avec_son):
    t = _lecon()
    son = {"audio_key": "v2/texte-t1.mp3", "audio_text_hash": "h"} if avec_son else {"audio_key": None, "audio_text_hash": None}
    t["lesson_texts"] = [{**_t(section_id="s-1", text=EN, lang="en", read_aloud=avec_son), **son}]
    fichiers = {}
    if avec_son:
        mp3 = tmp_path / "texte.mp3"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=7.4", "-ac", "1", str(mp3)], check=True)
        fichiers["lecons-audio/v2/texte-t1.mp3"] = mp3.read_bytes()
    journal: list[str] = []
    base = FausseBase(t, fichiers=fichiers, prochain=[JOB])
    r = fab.fabriquer(base, JOB, tmp_path, journal=journal.append)
    assert [a for a in base.appels if a[0] == "video_export_done"][0][1]["p_error"] is None
    fichier = tmp_path / "verif.mp4"
    fichier.write_bytes(base.envoyes["exports/u-charles/e-1-1.mp4"])
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(fichier)], capture_output=True, text=True, check=True).stdout)
    assert abs(float(info["format"]["duration"]) - r["duree"]) < 0.8
    # Titre (3 s), partie (3 s), phrase (3 s), « Lisez attentivement le texte. » (3 s), texte (8 s lu / 15 s sans lecture), fin (3 s).
    assert r["duree"] == 3 + 3 + 3 + 3 + (8 if avec_son else 15) + 3
    assert ("telecharger", "lecons-audio/v2/texte-t1.mp3") in base.appels if avec_son else True
    # Journaux : des nombres seulement, jamais le texte.
    assert not any("river" in l or "Le matin" in l or "Auteur" in l for l in journal)
