"""Ordre n° 88 bis : l'échec du 18 décembre (NameError dans charger).

Le workflow lance `python -m video.fabriquer` : le module s'exécute sous le nom « __main__ » et `main()` part dès
la ligne `if __name__ == "__main__"`. Une fonction définie APRÈS cette ligne (`_exercices`) n'existait donc pas
encore : NameError à chaque vidéo. Les tests importaient le module normalement et ne le voyaient pas.
"""
from __future__ import annotations

import ast
import os
import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

from video import images, montage
from video.tests.test_video import JOB, FausseBase

RACINE = Path(__file__).resolve().parents[2]


def _apres_main(chemin: Path) -> list[str]:
    """Les définitions placées après le bloc `if __name__ == "__main__"` d'un module."""
    corps = ast.parse(chemin.read_text(encoding="utf-8")).body
    for i, n in enumerate(corps):
        if isinstance(n, ast.If) and "__main__" in ast.unparse(n.test) and "__name__" in ast.unparse(n.test):
            return [m.name for m in corps[i + 1:] if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    return []


@pytest.mark.parametrize("chemin", sorted(p for d in ("video", "voix") for p in (RACINE / d).rglob("*.py") if "tests" not in p.parts), ids=lambda p: str(p.relative_to(RACINE)))
def test_rien_n_est_defini_apres_le_lancement(chemin):
    assert _apres_main(chemin) == []


def _son(cle: str | None = None) -> dict[str, Any]:
    return {"audio_key": cle, "audio_text_hash": "h" if cle else None}


def lecon_commentaire() -> dict[str, list[dict[str, Any]]]:
    """Une copie de même forme que la leçon n° 2 de philosophie (commentaire de texte) : fiche complète, introduction,
    deux parties avec sous-parties, conclusion, phrases, exemples, exercices (après une partie, à la fin, à l'écoute),
    images, tracé et clips. Textes inventés (la vraie leçon n'est pas lisible d'ici : aucun accès à la base)."""
    sec = lambda i, code, titre, niveau=1, parent=None, ordre=1: {"id": i, "version_id": "v2", "parent_id": parent, "code": code, "title": titre, "level": niveau, "sort_order": ordre, **_son()}  # noqa: E731
    phrase = lambda i, s, ordre, texte, cle=None: {"id": i, "section_id": s, "sort_order": ordre, "text": texte, "is_essential": ordre == 1, **_son(cle)}  # noqa: E731
    return {
        "lesson_versions": [{"id": "v2", "lesson_id": "l2", "title": "Le commentaire de texte", "objectives": "Savoir **expliquer** un texte.",
                             "learning_situation": "Ton professeur te donne un extrait de Descartes.", "situation_instruction": "Lis l’extrait et repère la thèse."}],
        "lessons": [{"id": "l2", "number": 2, "title": "Le commentaire de texte", "theme_id": "t1"}],
        "themes": [{"id": "t1", "competency_id": "c1"}],
        "competencies": [{"id": "c1", "subject_id": "s1", "class_id": "k1"}],
        "subjects": [{"id": "s1", "name": "Philosophie"}],
        "classes": [{"id": "k1", "name": "Terminale"}],
        "ai_professors": [{"id": "pB", "name": "M. Beta", "portrait_key": None, "subject_id": "s1"}],
        "lesson_sections": [
            sec("s-in", "INTRO", "Introduction", ordre=0), sec("s-1", "I", "Comprendre le texte", ordre=1),
            sec("s-1a", "A", "La thèse", 2, "s-1", 1), sec("s-1b", "B", "Les arguments", 2, "s-1", 2),
            sec("s-2", "II", "Rédiger le commentaire", ordre=2), sec("s-co", "CONCL", "Conclusion", ordre=9),
        ],
        "lesson_sentences": [
            phrase("p1", "s-in", 1, "Un commentaire explique un texte."), phrase("p2", "s-1a", 1, "La thèse est l’idée **défendue**.", "v2/p2.mp3"),
            phrase("p3", "s-1b", 1, "Repère les connecteurs $\\Rightarrow$ logiques."), phrase("p4", "s-2", 1, "Suis le plan du texte."),
            phrase("p5", "s-2", 3, "Cite ___ le texte."), phrase("p6", "s-co", 1, "Termine par une ouverture."),
        ],
        "lesson_examples": [{"id": "x1", "section_id": "s-1a", "sort_order": 1, "text": "« Je pense, donc je suis. »", **_son()}],
        "exercises": [
            {"id": "e1", "version_id": "v2", "after_section_id": "s-1", "type": "application", "statement": "Donne la thèse.", "audio_only": False, "sort_order": 1, **_son()},
            {"id": "e2", "version_id": "v2", "after_section_id": None, "type": "entrainement", "statement": "Commente l’extrait.", "audio_only": True, "sort_order": 2, **_son()},
        ],
        "lesson_figures": [
            {"id": "f1", "section_id": "s-2", "sort_order": 2, "kind": "image", "spec": None, "step_audio": None, "image_key": "v2/f1.png", "width": 800, "height": 600,
             "caption": "Plan du commentaire", "spoken_text": None, "source": None, **_son()},
            {"id": "f2", "section_id": "s-1b", "sort_order": 2, "kind": "trace", "spec": {"etapes": [{"dit": "On trace la flèche."}, {"dit": "On écrit la conclusion."}]},
             "step_audio": [{"key": "v2/f2-0.mp3", "hash": "h"}], "image_key": None, "width": None, "height": None, "caption": "Schéma", "spoken_text": None, "source": None, **_son()},
        ],
        "lesson_version_clips": [{"part": "titre", **_son("v2/titre.mp3")}],
    }


class _Reponse:
    def __init__(self, v: Any):
        self.v, self.content = v, (b"x" if v is not None else b"")

    def json(self) -> Any:
        return self.v


def test_lancement_comme_le_workflow_sans_name_error(monkeypatch, tmp_path):
    """`python -m video.fabriquer`, comme dans le workflow : la vidéo de la leçon se fabrique, sans échec."""
    sons = {f"lecons-audio/{k}": b"son" for k in ("v2/p2.mp3", "v2/f2-0.mp3", "v2/titre.mp3")}
    base = FausseBase(lecon_commentaire(), fichiers=sons, prochain=[JOB])

    class FauxSupabase:  # remplace le client de voix/ : aucun appel réseau
        def __init__(self, *_a: Any, **_k: Any) -> None: ...
        def _requete(self, _m: str, chemin: str, json: Any = None, headers: Any = None) -> _Reponse:
            return _Reponse(base.rpc(chemin.rsplit("/", 1)[1], json))
        def _verifier(self, *_a: Any) -> None: ...
        def __getattr__(self, nom: str) -> Any:
            return getattr(base, nom)

    import voix.mbeta.supabase as client

    monkeypatch.setattr(client, "Supabase", FauxSupabase)
    monkeypatch.setattr(images, "png", lambda *_a, **_k: b"png")
    monkeypatch.setattr(montage, "ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(montage, "duree_audio", lambda *_a: 2.0)

    def segment(_i: Path, _s: Path | None, _l: float, seg: Path, _o: str) -> int:
        seg.write_bytes(b"seg")
        return 3

    monkeypatch.setattr(montage, "segment", segment)
    monkeypatch.setattr(montage, "assembler", lambda _c, sortie, _o: sortie.write_bytes(b"video"))
    monkeypatch.setenv("SUPABASE_URL", "https://faux.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "cle-factice")
    monkeypatch.setattr(sys, "argv", ["fabriquer"])
    monkeypatch.delitem(sys.modules, "video.fabriquer", raising=False)  # exécution neuve, sous le nom « __main__ »
    with pytest.raises(SystemExit) as fin:
        runpy.run_module("video.fabriquer", run_name="__main__")
    assert fin.value.code == 0
    done = [a[1] for a in base.appels if a[0] == "video_export_done"]
    assert len(done) == 1 and done[0]["p_error"] is None, done
    assert done[0]["p_keys"] == ["u-charles/e-1-1.mp4"] and os.path.basename(done[0]["p_keys"][0]) == "e-1-1.mp4"
