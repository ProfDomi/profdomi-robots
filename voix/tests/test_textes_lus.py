from mbeta.selection import (
    chemin_fiche,
    elements_exercices,
    elements_fiche,
    elements_parties,
    index_des_sons,
    repartir,
)
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser
from mbeta.textes_lus import romain_vers_entier, texte_exercice, texte_partie, textes_fiche

REGLES = charger_regles()
REGLAGES = charger_reglages()


def sec(code, title, level=1, parent=None, **kw):
    return {"id": f"s-{code}", "version_id": "v", "parent_id": parent, "code": code, "title": title, "level": level, "sort_order": 1, **kw}


def test_titres_des_parties():
    assert texte_partie(sec("INTRO", "Introduction générale")) == "Introduction"
    assert texte_partie(sec("CONCL", "Conclusion")) == "Conclusion"
    assert texte_partie(sec("I", "Comprendre le sujet")) == "Première partie : Comprendre le sujet"
    assert texte_partie(sec("II", "Construire le plan")) == "Deuxième partie : Construire le plan"
    assert texte_partie(sec("IV", "Rédiger")) == "Quatrième partie : Rédiger"
    assert texte_partie(sec("A", "Les mots clés", 2, "p")) == "A. Les mots clés"
    assert texte_partie(sec("1", "Définir", 3, "p")) == "1. Définir"
    assert texte_partie(sec("a", "Un exemple", 4, "p")) == "a. Un exemple"
    assert romain_vers_entier("XIV") == 14 and romain_vers_entier("Z") is None


def test_enonces_des_exercices_sans_corrige():
    x = {"type": "application", "statement": "Soulignez les mots clés.", "correction": "SECRET"}
    assert texte_exercice(x) == "Exercice d'application. Soulignez les mots clés."
    assert texte_exercice({"type": "entrainement", "statement": "Rédigez."}) == "Exercice d'entraînement. Rédigez."
    assert "SECRET" not in texte_exercice(x)
    assert texte_exercice({"type": "application", "statement": "  "}) == ""


def test_fiche():
    lecon = {"id": "L1", "number": 1, "title": "La dissertation", "objectives": "Savoir disserter.", "learning_situation": "", "situation_instruction": "Lis le sujet."}
    assert textes_fiche(lecon) == {
        "titre": "Leçon 1 : La dissertation",
        "objectifs": "Objectifs de la leçon. Savoir disserter.",
        "consigne": "Consigne. Lis le sujet.",
    }  # la situation vide n'a pas de son
    assert chemin_fiche("L1", "v3", "objectifs", "abcdef0123456789") == "L1/v3/fiche-objectifs-abcdef012345.mp3"


def test_choix_des_titres_exercices_et_fiche():
    versions = [{"id": "v", "lesson_id": "L1", "status": "publie"}, {"id": "b", "lesson_id": "L1", "status": "brouillon"}]
    parties = elements_parties(versions, [sec("I", "Comprendre"), {**sec("II", "Brouillon"), "version_id": "b"}], REGLES, REGLAGES)
    assert [e.texte for e in parties] == ["Première partie : Comprendre"]
    assert parties[0].chemin.startswith("L1/v/partie-s-I-")
    exos = elements_exercices(versions, [{"id": "x", "version_id": "v", "type": "application", "statement": "Fais-le.", "sort_order": 1}], REGLES, REGLAGES)
    assert exos[0].texte == "Exercice d'application. Fais-le." and exos[0].table == "exercises"
    assert exos[0].chemin.startswith("L1/v/exercice-x-")
    # La fiche vient de chaque version (numéro pris dans la leçon) ; les brouillons sont ignorés.
    versions = [
        {"id": "v", "lesson_id": "L1", "status": "publie", "title": "T", "objectives": "O.", "learning_situation": None, "situation_instruction": None},
        {"id": "v2", "lesson_id": "L1", "status": "soumis", "title": "T2", "objectives": None, "learning_situation": None, "situation_instruction": None},
        {"id": "b", "lesson_id": "L1", "status": "brouillon", "title": "Brouillon", "objectives": "X.", "learning_situation": None, "situation_instruction": None},
    ]
    lecon = {"id": "L1", "number": 1, "title": "Copie de la leçon"}
    deja = {"version_id": "v", "part": "titre", "audio_key": "k", "audio_text_hash": empreinte(normaliser("Leçon 1 : T", REGLES), REGLAGES)}
    fiche = elements_fiche(versions, [lecon], [deja], REGLES, REGLAGES)
    assert [(e.id, e.texte, e.table) for e in fiche] == [
        ("v:objectifs", "Objectifs de la leçon. O.", "lesson_version_clips"),  # titre de v déjà à jour
        ("v2:titre", "Leçon 1 : T2", "lesson_version_clips"),
    ]
    assert fiche[1].chemin.startswith("L1/v2/fiche-titre-")


def test_reutilisation_entre_tables():
    """Un titre de partie identique à une phrase déjà lue reprend son son, sans calcul."""
    versions = [{"id": "v", "lesson_id": "L1", "status": "soumis"}]
    titre = elements_parties(versions, [sec("INTRO", "Introduction")], REGLES, REGLAGES)[0]
    index = index_des_sons([{"audio_key": "L1/v0/phrase-p.mp3", "audio_text_hash": titre.empreinte}])
    reutilisables, a_fabriquer = repartir([titre], index, existe=lambda c: True)
    assert reutilisables == [(titre, "L1/v0/phrase-p.mp3")] and a_fabriquer == []
