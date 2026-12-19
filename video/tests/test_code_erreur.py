"""Ordre n° 88 : le code court d'une erreur imprévue (« OSError / image ») ne contient jamais le texte de la leçon."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from video import fabriquer as fab
from video import images, montage
from video.tests.test_video import JOB, FausseBase, _lecon

# Tout le texte de la leçon d'essai : titres, phrase, matière, classe.
TEXTES = ["La dissertation", "Lire le sujet", "Lis le sujet deux fois.", "Philosophie", "Terminale"]
INDISCRET = " — ".join(TEXTES)  # message d'erreur qui recopie la leçon : il ne doit jamais ressortir


class BaseQuiCasse(FausseBase):
    def __init__(self, *a: Any, casse_lire: bool = False, casse_envoi: bool = False, **k: Any):
        super().__init__(*a, **k)
        self.casse_lire, self.casse_envoi = casse_lire, casse_envoi

    def lire(self, table: str, select: str, filtres: dict[str, str] | None = None) -> list[dict[str, Any]]:
        if self.casse_lire:
            raise RuntimeError(INDISCRET)
        return super().lire(table, select, filtres)

    def televerser(self, bucket: str, chemin: str, contenu: bytes, type_mime: str) -> None:
        if self.casse_envoi:
            raise ConnectionError(INDISCRET)
        super().televerser(bucket, chemin, contenu, type_mime)


def _casse(err: BaseException):
    def f(*_a: Any, **_k: Any) -> Any:
        raise err
    return f


def _faux_segment(_img: Path, _son: Path | None, _longueur: float, seg: Path, _outil: str) -> int:
    seg.write_bytes(b"seg")
    return 3


def _faux_assembler(_chemins: list[Path], sortie: Path, _outil: str) -> None:
    sortie.write_bytes(b"video")


def _preparer(monkeypatch: pytest.MonkeyPatch, etape: str) -> FausseBase:
    """Une base et des outils factices qui cassent exactement à l'étape demandée, avec un message qui recopie la leçon."""
    monkeypatch.setattr(images, "png", lambda *_a, **_k: b"png")
    monkeypatch.setattr(montage, "segment", _faux_segment)
    monkeypatch.setattr(montage, "assembler", _faux_assembler)
    monkeypatch.setattr(montage, "duree_audio", lambda *_a: 2.0)
    if etape == "chargement":
        return BaseQuiCasse(_lecon(), prochain=[JOB], casse_lire=True)
    if etape == "image":
        monkeypatch.setattr(images, "png", _casse(OSError(INDISCRET)))
    elif etape == "son":
        monkeypatch.setattr(montage, "duree_audio", _casse(ValueError(INDISCRET)))
        return BaseQuiCasse(_lecon(avec_son="v2/p1.mp3"), fichiers={"lecons-audio/v2/p1.mp3": b"son"}, prochain=[JOB])
    elif etape == "segment":
        monkeypatch.setattr(montage, "segment", _casse(KeyError(INDISCRET)))
    elif etape == "assemblage":
        monkeypatch.setattr(montage, "assembler", _casse(MemoryError(INDISCRET)))
    elif etape == "envoi":
        return BaseQuiCasse(_lecon(), prochain=[JOB], casse_envoi=True)
    return BaseQuiCasse(_lecon(), prochain=[JOB])


ATTENDU = {
    "chargement": "RuntimeError",
    "image": "OSError",
    "son": "ValueError",
    "segment": "KeyError",
    "assemblage": "MemoryError",
    "envoi": "ConnectionError",
}


@pytest.mark.parametrize("etape", fab.ETAPES)
def test_code_type_et_etape_sans_texte_de_lecon(monkeypatch, tmp_path, etape):
    base = _preparer(monkeypatch, etape)
    journal: list[str] = []
    with pytest.raises(fab.ErreurVideo):
        fab.fabriquer(base, JOB, tmp_path, outil="ffmpeg", journal=journal.append)
    code = f"{ATTENDU[etape]} / {etape}"
    done = [a[1] for a in base.appels if a[0] == "video_export_done"]
    assert len(done) == 1 and done[0]["p_keys"] == []
    p_error = done[0]["p_error"]
    # Message général, puis le même code court que dans le journal.
    assert p_error == f"{fab.MSG_GENERAL} (code : {code})"
    assert f"Erreur technique : {code}." in journal
    # Jamais le texte de la leçon, ni le message de l'erreur, ni dans le message enregistré ni dans le journal.
    for t in [p_error, *journal]:
        for morceau in [*TEXTES, INDISCRET]:
            assert morceau not in t


def test_erreur_de_montage_garde_son_message_et_ajoute_le_code(monkeypatch, tmp_path):
    base = _preparer(monkeypatch, "aucune")
    monkeypatch.setattr(montage, "assembler", _casse(montage.ErreurMontage("L’assemblage de la vidéo a échoué.")))
    with pytest.raises(fab.ErreurVideo):
        fab.fabriquer(base, JOB, tmp_path, outil="ffmpeg", journal=lambda _: None)
    p_error = [a[1] for a in base.appels if a[0] == "video_export_done"][0]["p_error"]
    assert p_error == "L’assemblage de la vidéo a échoué. (code : ErreurMontage / assemblage)"


def test_son_manquant_reste_sans_code(tmp_path):
    # L'erreur prévue (son absent) garde son message exact : pas de code ajouté.
    base = FausseBase(_lecon(avec_son="v2/p1.mp3"), fichiers={}, prochain=[JOB])
    with pytest.raises(fab.ErreurVideo):
        fab.fabriquer(base, JOB, tmp_path, outil="ffmpeg", journal=lambda _: None)
    assert [a[1] for a in base.appels if a[0] == "video_export_done"][0]["p_error"] == fab.MSG_SON


def test_code_erreur_ne_garde_que_le_nom_et_une_etape_connue():
    e = OSError(INDISCRET)
    assert fab.code_erreur(e, "image") == "OSError / image"
    # Étape inconnue : « chargement », jamais un texte libre.
    assert fab.code_erreur(e, INDISCRET) == "OSError / chargement"
    # Nom de type qui n'est pas un identifiant (fabriqué avec du texte) : remplacé par « Erreur ».
    bizarre = type("La dissertation : Lis le sujet", (Exception,), {})
    assert fab.code_erreur(bizarre(INDISCRET), "son") == "Erreur / son"
    for etape in fab.ETAPES:
        code = fab.code_erreur(e, etape)
        assert all(m not in code for m in [*TEXTES, INDISCRET])
