"""Ordre n° 54 — les tracés dans la vidéo : une image fixe par étape, avec le son de l'étape."""
import math
from pathlib import Path

from video import traces
from video.sequence import sequence

SPEC = {
    "repere": {"xmin": -4, "xmax": 4, "ymin": -3, "ymax": 7},
    "etapes": [
        {"dit": "On place A.", "objets": [{"type": "point", "x": 0, "y": 1, "nom": "A", "couleur": "orange"}]},
        {"dit": "On place B.", "objets": [{"type": "point", "x": 2, "y": 5, "nom": "B"}]},
        {"dit": "On trace la droite.", "objets": [{"type": "droite", "de": "A", "a": "B", "couleur": "jaune"}, {"type": "courbe", "expr": "1/x"}, {"type": "aire", "expr": "x^2", "de": 0, "a": 1}]},
    ],
}


def test_analyseur_sans_eval():
    assert traces.valeur(traces.analyser("2*x + 1"), 3) == 7
    assert traces.valeur(traces.analyser("2^3^2"), 0) == 512
    assert traces.valeur(traces.analyser("sqrt(16) + abs(-2)"), 0) == 6
    assert math.isnan(traces.valeur(traces.analyser("sqrt(x)"), -1))
    for mauvais in ("2x", "(x+1", "foo(x)", "x $ 1"):
        try:
            traces.analyser(mauvais)
            raise AssertionError(mauvais)
        except traces.ErreurExpression:
            pass
    src = Path(traces.__file__).read_text(encoding="utf-8")
    assert "eval(" not in src and "exec(" not in src


def test_une_etape_video_par_etape_du_trace():
    entree = {
        "lesson": {"number": 1, "title": "T"},
        "sections": [{"id": "s1", "parent_id": None, "code": "I", "title": "Fonctions", "level": 1, "sort_order": 1}],
        "sentences": [{"id": "p1", "section_id": "s1", "sort_order": 1, "text": "Une phrase.", "audio_key": "a", "audio_text_hash": "h"}],
        "figures": [{"id": "t1", "section_id": "s1", "sort_order": 1, "kind": "trace", "spec": SPEC, "caption": "Fonction affine",
                     "step_audio": [{"hash": "h0", "key": "L/v/etape-t1-0.mp3"}, {"hash": None, "key": "vieux.mp3"}]}],
    }
    et = [e for e in sequence(entree) if e.kind == "trace"]
    assert [(e.id, e.key, e.text) for e in et] == [("t1-0", "L/v/etape-t1-0.mp3", "On place A."), ("t1-1", None, "On place B."), ("t1-2", None, "On trace la droite.")]
    assert [e.meta["etape"] for e in et] == [0, 1, 2]


def test_image_de_chaque_etape():
    for i in range(3):
        im = traces.image(SPEC, i, SPEC["etapes"][i]["dit"])
        assert im.size == (1280, 720)
    # Les objets s'ajoutent : l'étape 3 a plus de pixels clairs que l'étape 1.
    clair = lambda im: sum(1 for p in im.convert("L").getdata() if p > 150)  # noqa: E731
    assert clair(traces.image(SPEC, 2, "")) > clair(traces.image(SPEC, 0, ""))
    # Un objet incomplet n'empêche pas l'image.
    assert traces.image({"repere": SPEC["repere"], "etapes": [{"dit": "x", "objets": [{"type": "segment", "de": "Z", "a": "A"}, {"type": "courbe", "expr": "2x"}]}]}, 0, "x").size == (1280, 720)
