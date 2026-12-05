"""Ordre n° 49 — les langues vivantes : morceaux de langue, assemblage, empreintes, phrases des professeurs, écoute."""
import pytest

from generer import langues_des_matieres
from mbeta.langues import a_balise, morceaux_de_langue, sans_balises, texte_d_empreinte
from mbeta.selection import elements_a_generer, elements_exercices, elements_mbeta, elements_parties, preparer, texte_lu
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser
from mbeta.textes_lus import texte_exercice, texte_partie

REGLES, REGLAGES = charger_regles(), charger_reglages()
MIXTE = "Le [[en:present perfect]] se forme avec [[en:have]] + participe passé : [[en:I have eaten]]."


def test_decoupage_en_morceaux_de_langue():
    assert morceaux_de_langue(MIXTE, "fr") == [
        ("fr", "Le "), ("en", "present perfect"), ("fr", " se forme avec "), ("en", "have"), ("fr", " + participe passé : "), ("en", "I have eaten"),
    ]
    # Dans une leçon d'anglais, le français est balisé à son tour.
    assert morceaux_de_langue("[[fr:Attention :]] I have eaten.", "en") == [("fr", "Attention :"), ("en", " I have eaten.")]
    assert morceaux_de_langue("Hello [[en:world]]", "en") == [("en", "Hello world")]  # même langue : réunis
    assert a_balise(MIXTE) and not a_balise("Pas de balise [[xx:non]].")
    assert sans_balises(MIXTE) == "Le present perfect se forme avec have + participe passé : I have eaten."


def test_empreinte_inchangee_sans_balise_en_francais():
    for t in ("Bonjour.", "M. Beta explique la leçon 3.", "Résoudre $x^2$."):
        norm, h, _ = preparer(t, "fr", REGLES, REGLAGES)
        assert norm == normaliser(t, REGLES) and h == empreinte(normaliser(t, REGLES), REGLAGES)
    assert preparer("Bonjour.", "fr", REGLES, REGLAGES)[1] == "cab41f78d85aa1204cd5c483e18e4e10888c04f356311b9960247c0152f1f47d"


def test_empreinte_tient_compte_des_langues():
    fr = preparer("I have eaten.", "fr", REGLES, REGLAGES)[1]
    en = preparer("I have eaten.", "en", REGLES, REGLAGES)[1]
    tag = preparer("[[en:I have eaten.]]", "fr", REGLES, REGLAGES)[1]
    assert fr != en and tag == en  # la langue change le son ; « [[en:…]] » en français = un texte en anglais
    _, _, morceaux = preparer(MIXTE, "fr", REGLES, REGLAGES)
    assert [l for _, l in morceaux] == ["fr", "en", "fr", "en", "fr", "en"]
    assert texte_d_empreinte([("fr", "a")], "fr") == "a" and texte_d_empreinte([("en", "a")], "en") == "[[en:a]]"
    # Les règles de prononciation françaises ne touchent pas l'anglais (« M. » → « Monsieur » seulement en français).
    assert preparer("[[en:M. Smith]] et M. Beta", "fr", REGLES, REGLAGES)[2] == (("M. Smith", "en"), ("et Monsieur Beta", "fr"))


V = [{"id": "v1", "lesson_id": "l1", "status": "publie"}]
S = [{"id": "s1", "version_id": "v1", "parent_id": None, "code": "I", "title": "The present perfect", "level": 1, "sort_order": 1}]


def test_elements_d_une_lecon_d_anglais():
    phrases = [
        {"id": "p1", "section_id": "s1", "sort_order": 1, "text": "I have eaten.", "lang": None},
        {"id": "p2", "section_id": "s1", "sort_order": 2, "text": "On l'emploie pour un résultat présent.", "lang": "fr"},
    ]
    els = {e.id: e for e in elements_a_generer(V, S, phrases, [], REGLES, REGLAGES, langue="en")}
    assert els["p1"].langue == "en" and els["p1"].morceaux_lus == (("I have eaten.", "en"),)
    assert els["p2"].langue == "fr" and els["p2"].morceaux_lus == (("On l'emploie pour un résultat présent.", "fr"),)
    # « Première partie : » reste en français, le titre est en anglais.
    partie = elements_parties(V, S, REGLES, REGLAGES, langue="en")[0]
    assert partie.morceaux_lus == (("Première partie :", "fr"), ("The present perfect", "en"))
    assert texte_partie(S[0], "en") == "[[fr:Première partie :]] The present perfect" and texte_partie(S[0]) == "Première partie : The present perfect"
    x = {"id": "e1", "version_id": "v1", "type": "prononciation", "statement": "I have eaten.", "sort_order": 1}
    assert texte_exercice(x, "en") == "[[fr:Exercice de prononciation.]] I have eaten."
    assert elements_exercices(V, [x], REGLES, REGLAGES, langue="en")[0].morceaux_lus == (("Exercice de prononciation.", "fr"), ("I have eaten.", "en"))
    assert texte_lu("partie", S[0], "en") == texte_partie(S[0], "en")


def test_phrases_des_professeurs_dans_leur_langue():
    phrases = [{"id": "m1", "text": "Bonne question !", "sort_order": 1}, {"id": "m2", "text": "Good question!", "lang": "en", "sort_order": 2}]
    els = {e.id: e for e in elements_mbeta(phrases, REGLES, REGLAGES)}
    assert els["m1"].langue == "fr" and els["m2"].langue == "en"
    # La phrase française garde son empreinte d'avant (aucun son refait).
    assert els["m1"].empreinte == empreinte(normaliser("Bonne question !", REGLES), REGLAGES)


class FausseBase:
    def __init__(self, avec_lang=True):
        self.avec_lang = avec_lang

    def lire(self, table, select, filtres=None):
        if "lang" in select and not self.avec_lang:
            raise RuntimeError("colonne absente")
        rows = [{"id": "s1", "name": "Anglais", "lang": "en"}, {"id": "s2", "name": "Philosophie", "lang": "fr"}, {"id": "s3", "name": "Espagnol LV2", "lang": None}]
        return [{k: v for k, v in r.items() if k in select.split(",")} for r in rows]


def test_langue_de_la_matiere_par_la_colonne_puis_le_nom_en_secours():
    assert langues_des_matieres(FausseBase()) == {"s1": "en", "s2": "fr", "s3": "es"}
    assert langues_des_matieres(FausseBase(avec_lang=False)) == {"s1": "en", "s2": "fr", "s3": "es"}


np = pytest.importorskip("numpy")


class FausseEcoute:
    def __init__(self):
        self.langues, self.temps_s, self.nombre = [], 0.0, 0

    def transcrire(self, son, sr, langue="fr"):
        self.langues.append(langue)
        self.nombre += 1
        return {"fr": "le se forme avec", "en": "present perfect"}.get(langue, "")


def _synth(ecoute=None):
    from mbeta.synthese import Synthetiseur
    from mbeta.ecoute import reglages_ecoute

    s = object.__new__(Synthetiseur)
    s.reglages = charger_reglages()
    s.sr = 1000
    s.ecouteur = ecoute
    s.reglages_e = reglages_ecoute(s.reglages)
    appels = []

    def faux(texte, graine):
        appels.append((texte, s.langue_en_cours))
        return np.full(int(len(texte) * 80), 0.5, dtype=np.float32), []

    s._synth = faux
    return s, appels


def test_assemblage_des_morceaux_avec_une_courte_pause_sans_clic():
    s, appels = _synth()
    res = s.generer_morceaux((("Le", "fr"), ("present perfect", "en"), ("se forme avec have.", "fr")))
    assert [l for _, l in appels] == ["fr", "en", "fr"]  # chaque morceau dans sa langue (même voix)
    son = res.son
    assert son[0] == 0.0 and son[-1] == 0.0  # fondus : pas de clic
    # 2 pauses de 120 ms entre les morceaux (zéros consécutifs).
    zeros = np.flatnonzero(son == 0)
    assert len(zeros) >= 2 * 120
    one = s.generer_morceaux((("Bonjour.", "fr"),))
    assert len(one.son) > 0 and appels[-1] == ("Bonjour.", "fr")


def test_ecoute_par_morceau_dans_sa_langue_et_morceaux_courts():
    e = FausseEcoute()
    s, _ = _synth(e)
    res = s.generer_morceaux((("Le present perfect se forme avec", "fr"), ("present perfect", "en")))
    assert e.langues[:2] == ["fr", "en"]
    # « present perfect » (2 mots) : jugé sur sa durée seulement (pas de taux d'erreur).
    from mbeta.ecoute import juger, reglages_ecoute

    assert juger("present perfect", "x", reglages_ecoute(charger_reglages()), "en").taux is None
    assert res.son.dtype == np.float32
