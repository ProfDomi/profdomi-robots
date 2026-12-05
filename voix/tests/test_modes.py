import ast
from pathlib import Path


def test_tous_les_appels_utilisent_le_resultat_de_la_synthese():
    """generer() renvoie un Resultat (son + reprises) : aucun appel ne doit le traiter comme un son brut."""
    arbre = ast.parse((Path(__file__).resolve().parent.parent / "generer.py").read_text(encoding="utf-8"))
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Assign) and isinstance(noeud.value, ast.Call):
            f = noeud.value.func
            if isinstance(f, ast.Attribute) and f.attr == "generer" and isinstance(f.value, ast.Name) and f.value.id == "synth":
                assert [t.id for t in noeud.targets if isinstance(t, ast.Name)] == ["res"]
