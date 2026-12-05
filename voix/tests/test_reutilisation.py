from mbeta.selection import (
    Element,
    candidats_reutilisation,
    elements_a_generer,
    index_des_sons,
    meme_lecon,
    repartir,
)
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser

REGLES = charger_regles()
REGLAGES = charger_reglages()


def h(texte):
    return empreinte(normaliser(texte, REGLES), REGLAGES)


def element(id_, texte, lecon="L1", version="v2", ancien=None):
    norm = normaliser(texte, REGLES)
    return Element("phrase", id_, lecon, version, "soumis", texte, norm, empreinte(norm, REGLAGES), ancien, (1, 1))


def test_index_des_sons_ignore_les_sons_invalides():
    index = index_des_sons(
        [
            {"audio_key": "L1/v1/a.mp3", "audio_text_hash": "H1"},
            {"audio_key": "L1/v1/a.mp3", "audio_text_hash": "H1"},  # doublon
            {"audio_key": "L1/v1/b.mp3", "audio_text_hash": None},  # texte modifié depuis
            {"audio_key": None, "audio_text_hash": "H2"},
        ]
    )
    assert index == {"H1": ["L1/v1/a.mp3"]}


def test_phrase_identique_de_la_version_2_reutilise_le_son_de_la_version_1():
    v2 = element("p-v2", "Lire le sujet plusieurs fois.")
    index = {v2.empreinte: ["L1/v1/phrase-p-v1-abc.mp3"]}
    reutilisables, a_fabriquer = repartir([v2], index, existe=lambda cle: True)
    assert reutilisables == [(v2, "L1/v1/phrase-p-v1-abc.mp3")]
    assert a_fabriquer == []
    assert meme_lecon(v2, "L1/v1/phrase-p-v1-abc.mp3")


def test_pas_de_reutilisation_si_le_fichier_nexiste_plus_ou_si_le_texte_differe():
    v2 = element("p-v2", "Lire le sujet plusieurs fois.")
    autre = element("p-autre", "Une phrase différente.")
    index = {v2.empreinte: ["L1/v1/efface.mp3"], h("Autre texte."): ["L1/v1/x.mp3"]}
    reutilisables, a_fabriquer = repartir([v2, autre], index, existe=lambda cle: False)
    assert reutilisables == [] and a_fabriquer == [v2, autre]


def test_les_fichiers_de_la_meme_lecon_passent_en_premier():
    el = element("p", "Bonjour.", lecon="L2")
    index = {el.empreinte: ["L1/v1/a.mp3", "L2/v1/b.mp3"]}
    assert candidats_reutilisation(el, index) == ["L2/v1/b.mp3", "L1/v1/a.mp3"]
    # le premier fichier existant est choisi
    reutilisables, _ = repartir([el], index, existe=lambda cle: cle == "L1/v1/a.mp3")
    assert reutilisables == [(el, "L1/v1/a.mp3")]
    assert not meme_lecon(el, "L1/v1/a.mp3")  # autre leçon : le fichier sera copié


def test_refaire_force_un_element_pourtant_a_jour():
    versions = [{"id": "v1", "lesson_id": "L1", "status": "publie"}]
    sections = [{"id": "s", "version_id": "v1", "sort_order": 1}]
    phrases = [{"id": "p", "section_id": "s", "sort_order": 1, "text": "Bonjour.", "audio_key": "k", "audio_text_hash": h("Bonjour.")}]
    assert elements_a_generer(versions, sections, phrases, [], REGLES, REGLAGES) == []
    forces = elements_a_generer(versions, sections, phrases, [], REGLES, REGLAGES, frozenset({"p"}))
    assert [e.id for e in forces] == ["p"]
