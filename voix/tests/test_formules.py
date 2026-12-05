"""Ordre n° 48 — les formules dites en français : mêmes cas que le site, texte dit, empreintes inchangées."""
import json
from pathlib import Path

import pytest

from mbeta.parle import a_formule, decouper, parler_formule, parler_texte
from mbeta.selection import elements_a_generer, elements_exercices, elements_parties, texte_lu
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser

# Les mêmes cas que le site (copie gardée à l'identique des deux côtés).
CAS = json.loads((Path(__file__).resolve().parent / "parle-cas.json").read_text(encoding="utf-8"))
REGLES, REGLAGES = charger_regles(), charger_reglages()


@pytest.mark.parametrize("cas", CAS["formules"], ids=[c["tex"] for c in CAS["formules"]])
def test_meme_conversion_que_le_site(cas):
    assert parler_formule(cas["tex"]) == cas["dit"]


@pytest.mark.parametrize("cas", CAS["textes"], ids=[c["texte"] for c in CAS["textes"]])
def test_textes_avec_formules(cas):
    assert parler_texte(cas["texte"]) == cas["dit"]


def test_au_moins_60_cas_et_les_regles_de_l_ordre():
    assert len(CAS["formules"]) + len(CAS["textes"]) >= 60
    dits = {c["tex"]: c["dit"] for c in CAS["formules"]}
    assert dits["x^2"] == "x au carré" and dits["x^3"] == "x au cube" and dits["x^n"] == "x puissance n"
    assert dits["\\frac{a}{b}"] == "a sur b" and dits["\\frac{x+1}{x-1}"].startswith("la fraction de numérateur")
    assert dits["\\sqrt[3]{x}"] == "racine cubique de x" and dits["x_1"] == "x indice 1"
    assert dits["\\lim_{x \\to +\\infty}"] == "limite quand x tend vers plus l'infini"
    assert dits["[a ; b]"] == "intervalle fermé a b" and dits["|x|"] == "valeur absolue de x"
    assert dits["\\ce{H2O}"] == "H deux O" and "équilibre" in dits["\\ce{N2 + 3H2 <=> 2NH3}"]


def test_le_dollar_du_prix_reste_un_dollar():
    for t in ("10 $", "Il coûte 5$ ou 6 $.", "Le prix : \\$5", "$ 3"):
        assert not a_formule(t)
    assert [type(p).__name__ for p in decouper("a $x$ b")] == ["str", "Formule", "str"]
    assert decouper("$$x^2$$")[0].seule


def test_aucun_changement_pour_un_texte_sans_formule():
    # Même texte normalisé et même empreinte qu'avant l'ordre n° 48 : aucun son existant n'est refait.
    for t in ("Bonjour.", "Le prix est de 10 $.", "M. Beta explique la leçon 3.", "**Important** : lis le sujet."):
        assert parler_texte(t) == t
    assert empreinte(normaliser("Bonjour.", REGLES), REGLAGES) == "cab41f78d85aa1204cd5c483e18e4e10888c04f356311b9960247c0152f1f47d"
    assert normaliser("Il coûte 10 $.", REGLES) == "Il coûte 10 $."


def test_la_voix_dit_la_formule_en_francais():
    assert normaliser("Résoudre $x^2 + 3x - 4 = 0$ dans $\\mathbb{R}$.", REGLES) == "Résoudre x au carré plus 3 x moins 4 égale 0 dans R."
    assert normaliser("Le prix est \\$5.", REGLES) == "Le prix est $5."


V = [{"id": "v1", "lesson_id": "l1", "status": "publie"}]
S = [{"id": "s1", "version_id": "v1", "parent_id": None, "code": "I", "title": "Les puissances $x^n$", "level": 1, "sort_order": 1}]


def test_texte_lu_est_le_texte_dit():
    phrase = {"id": "p1", "section_id": "s1", "sort_order": 1, "text": "On a $x^2$.", "spoken_text": "On a x deux fois."}
    sans = {"id": "p2", "section_id": "s1", "sort_order": 2, "text": "On a $x^2$.", "spoken_text": None}
    els = {e.id: e for e in elements_a_generer(V, S, [phrase, sans], [], REGLES, REGLAGES)}
    assert els["p1"].texte_normalise == "On a x deux fois."
    assert els["p2"].texte_normalise == "On a x au carré."  # conversion automatique
    assert texte_lu("phrase", phrase) == "On a x deux fois."
    # Le titre dit et l'énoncé dit
    partie = elements_parties(V, [{**S[0], "spoken_title": "Les puissances de x"}], REGLES, REGLAGES)[0]
    assert partie.texte_normalise == "Première partie : Les puissances de x"
    assert elements_parties(V, S, REGLES, REGLAGES)[0].texte_normalise == "Première partie : Les puissances x puissance n"
    x = {"id": "e1", "version_id": "v1", "type": "application", "statement": "Calcule $\\sqrt{16}$.", "sort_order": 1}
    assert elements_exercices(V, [x], REGLES, REGLAGES)[0].texte_normalise == "Exercice d'application. Calcule racine carrée de 16."
    assert elements_exercices(V, [{**x, "spoken_statement": "Calcule la racine de seize."}], REGLES, REGLAGES)[0].texte_normalise == "Exercice d'application. Calcule la racine de seize."


def test_changer_le_texte_dit_change_l_empreinte():
    a = elements_a_generer(V, S, [{"id": "p1", "section_id": "s1", "text": "$x^2$", "spoken_text": None}], [], REGLES, REGLAGES)[0]
    b = elements_a_generer(V, S, [{"id": "p1", "section_id": "s1", "text": "$x^2$", "spoken_text": "x deux"}], [], REGLES, REGLAGES)[0]
    assert a.empreinte != b.empreinte
