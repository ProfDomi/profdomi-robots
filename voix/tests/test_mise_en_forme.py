"""Ordre n° 37 : la mise en forme (Markdown restreint) n'est jamais lue à voix haute ; un texte simple garde son empreinte."""
from mbeta.texte import a_mise_en_forme, charger_regles, charger_reglages, empreinte, normaliser, sans_mise_en_forme

REGLES = charger_regles()
REGLAGES = charger_reglages()


def test_texte_sans_mise_en_forme_inchange():
    for t in ["La conscience est la connaissance de soi.", "1. Introduction\n- un tiret", "Prix : 2*3 francs.", "Ligne A\nLigne B"]:
        assert not a_mise_en_forme(t)
        assert sans_mise_en_forme(t) == t
        # Même texte normalisé, donc même empreinte qu'avant l'ordre n° 37 : aucun son refait pour rien.
        assert empreinte(normaliser(t, REGLES), REGLAGES) == empreinte(normaliser(sans_mise_en_forme(t), REGLES), REGLAGES)


def test_symboles_retires_avant_la_synthese():
    assert sans_mise_en_forme("Un **mot** *penché* et ++souligné++.") == "Un mot penché et souligné."
    assert sans_mise_en_forme("## Titre\n\n> cité") == "Titre\n\ncité"
    assert sans_mise_en_forme("| a | b |\n| --- | --- |\n| 1 | 2 |") == "a ; b\n1 ; 2"
    assert sans_mise_en_forme("\\*pas en italique\\*") == "*pas en italique*"
    assert "++" not in normaliser("Le ++mot++ souligné.", REGLES)


def test_empreinte_du_texte_sans_symboles():
    """Un texte mis en forme a l'empreinte de son texte sans symboles : même son que le texte simple."""
    simple = "Un mot important."
    forme = "Un **mot** important."
    assert empreinte(normaliser(forme, REGLES), REGLAGES) == empreinte(normaliser(simple, REGLES), REGLAGES)
