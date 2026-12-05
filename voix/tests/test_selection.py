from mbeta.selection import besoin_de_son, chemin_fichier, elements_a_generer
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser

REGLES = charger_regles()
REGLAGES = charger_reglages()


def h(texte):
    return empreinte(normaliser(texte, REGLES), REGLAGES)


def test_chemin_du_fichier():
    assert chemin_fichier("L1", "V2", "phrase", "P9", "abcdef0123456789") == "L1/V2/phrase-P9-abcdef012345.mp3"
    assert chemin_fichier("L1", "V2", "exemple", "E1", "f" * 64).endswith("exemple-E1-ffffffffffff.mp3")


def test_besoin_de_son():
    assert besoin_de_son(None, None, "x")
    assert besoin_de_son("a.mp3", None, "x")  # texte modifié : la base a vidé l'empreinte
    assert besoin_de_son("a.mp3", "y", "x")  # réglages ou voix changés
    assert not besoin_de_son("a.mp3", "x", "x")


VERSIONS = [
    {"id": "vb", "lesson_id": "L1", "status": "brouillon"},
    {"id": "vs", "lesson_id": "L2", "status": "soumis"},
    {"id": "vp", "lesson_id": "L3", "status": "publie"},
    {"id": "va", "lesson_id": "L4", "status": "approuve"},
    {"id": "vx", "lesson_id": "L5", "status": "archive"},
]
SECTIONS = [
    {"id": "sb", "version_id": "vb", "sort_order": 1},
    {"id": "ss", "version_id": "vs", "sort_order": 1},
    {"id": "sp", "version_id": "vp", "sort_order": 1},
    {"id": "sa", "version_id": "va", "sort_order": 1},
    {"id": "sx", "version_id": "vx", "sort_order": 1},
]


def ligne(id_, section, texte, key=None, hash_=None, ordre=1):
    return {"id": id_, "section_id": section, "text": texte, "audio_key": key, "audio_text_hash": hash_, "sort_order": ordre}


def test_choix_des_elements_et_priorite():
    phrases = [
        ligne("p-brouillon", "sb", "Brouillon : pas de voix."),
        ligne("p-soumis", "ss", "Envoyée."),
        ligne("p-publie", "sp", "Publiée."),
        ligne("p-approuve", "sa", "Approuvée."),
        ligne("p-archive", "sx", "Archivée : pas de voix."),
        ligne("p-a-jour", "sp", "Déjà prête.", "L3/vp/phrase-p-a-jour-x.mp3", h("Déjà prête.")),
        ligne("p-modifiee", "sp", "Texte modifié.", "ancien.mp3", None),
        ligne("p-vide", "sp", "   ✓ "),
    ]
    exemples = [ligne("e-publie", "sp", "Exemple publié.", ordre=1)]
    els = elements_a_generer(VERSIONS, SECTIONS, phrases, exemples, REGLES, REGLAGES)
    ids = [e.id for e in els]
    assert "p-brouillon" not in ids and "p-archive" not in ids
    assert "p-a-jour" not in ids and "p-vide" not in ids
    # publiées d'abord, puis approuvées, puis envoyées
    assert [e.statut for e in els] == sorted([e.statut for e in els], key=["publie", "approuve", "soumis"].index)
    assert ids[-1] == "p-soumis" and "p-approuve" in ids[-2]
    modifiee = next(e for e in els if e.id == "p-modifiee")
    assert modifiee.ancien_audio_key == "ancien.mp3"
    assert modifiee.chemin == f"L3/vp/phrase-p-modifiee-{h('Texte modifié.')[:12]}.mp3"
    ex = next(e for e in els if e.id == "e-publie")
    assert ex.table == "lesson_examples" and ex.chemin.startswith("L3/vp/exemple-e-publie-")


def test_phrase_inchangee_copiee_dans_une_nouvelle_version_nest_pas_regeneree():
    versions = [{"id": "v2", "lesson_id": "L1", "status": "soumis"}]
    sections = [{"id": "s2", "version_id": "v2", "sort_order": 1}]
    phrases = [
        ligne("copie", "s2", "Phrase inchangée.", "L1/v1/phrase-orig-abc.mp3", h("Phrase inchangée.")),
        ligne("changee", "s2", "Phrase corrigée.", "L1/v1/phrase-orig2-abc.mp3", None),
    ]
    assert [e.id for e in elements_a_generer(versions, sections, phrases, [], REGLES, REGLAGES)] == ["changee"]
