"""Ordre n° 98 (base n° 79) — les textes d'étude lus par le professeur virtuel (table lesson_texts)."""
import numpy as np

from generer import TABLES_OPTIONNELLES, ligne_douteuse, lire_textes, texte_actuel
from mbeta.selection import NOMS_GENRES, TABLES, elements_a_generer, elements_textes, preparer
from mbeta.textes_etude import (
    LISEZ, PAUSE_PARAGRAPHES_MS, SANS_EXTRAIT, lignes, nombre_de_lignes, numero_affiche, paragraphes, preparer_texte, sans_numeros_colles,
    secondes_de_lecture,
)
from mbeta.texte import charger_regles, charger_reglages
from test_langues import _synth

REGLES, REGLAGES = charger_regles(), charger_reglages()
VERSIONS = [{"id": "v1", "lesson_id": "L1", "status": "publie"}]
SECTIONS = [{"id": "s1", "version_id": "v1", "sort_order": 2}]

FR = (
    "Le fleuve coule sous le pont,\nles pirogues glissent sans bruit,\nle soleil se lève sur la lagune.\n"
    "Un enfant court vers l’école\nen 1960, son cahier serré contre lui.\n\n"
    "Il salue le pêcheur du matin\nqui répare ses filets au bord de\nl’eau."
)
EN = "The river flows under the bridge,\nand the boats glide without a sound.\n\nA child runs to school,\nholding his notebook close."


def _texte(text=FR, **k):
    return {"id": "t1", "section_id": "s1", "sort_order": 3, "text": text, "lang": None, "read_aloud": True, "audio_key": None, "audio_text_hash": None, **k}


# ---------------------------------------------------------------- Lignes : mêmes règles que le site


def test_lignes_numerotees_comme_le_site():
    ls = lignes(FR)
    assert [n for n, _ in ls] == [1, 2, 3, 4, 5, None, 6, 7, 8]  # la ligne vide n'a pas de numéro
    assert [numero_affiche(n) for n, _ in ls if n] == [None, None, None, None, 5, None, None, None]
    assert nombre_de_lignes(FR) == 8
    assert secondes_de_lecture(8) == 15 and secondes_de_lecture(10) == 15 and secondes_de_lecture(11) == 30 and secondes_de_lecture(0) == 15


def test_paragraphes_sans_point_ajoute_au_milieu_d_une_phrase():
    ps = paragraphes(FR)
    assert len(ps) == 2
    assert ps[1] == "Il salue le pêcheur du matin qui répare ses filets au bord de l’eau."
    # Mot coupé en fin de ligne : recollé sans espace, le trait d'union gardé (« peut-être » reste juste).
    assert paragraphes("Il viendra peut-\nêtre demain.") == ["Il viendra peut-être demain."]


# ---------------------------------------------------------------- Les numéros de ligne ne sont jamais lus


def test_numeros_jamais_lus():
    norm, _, morceaux, _ = preparer_texte(_texte(), "fr", REGLES, REGLAGES)
    # Le texte enregistré n'a pas de numéro : rien n'est ajouté ; un nombre du texte (1960) reste lu.
    assert "1960" in norm or "mille neuf cent soixante" in norm
    for n in ("5 ", " 10 "):
        assert not norm.startswith(n)
    colle = "1 Le fleuve coule sous le pont,\n2 les pirogues glissent,\n3 le soleil se lève.\n4 Un enfant court,\n5 son cahier serré."
    assert sans_numeros_colles(colle).split("\n")[0] == "Le fleuve coule sous le pont,"
    norm2, _, _, _ = preparer_texte(_texte(colle), "fr", REGLES, REGLAGES)
    assert not any(c.isdigit() for c in norm2)
    # Numéros seulement toutes les 5 lignes (comme dans un livre) : retirés aussi.
    livre = "\n".join(("5 " if i == 5 else "10 " if i == 10 else "") + f"Ligne {chr(96 + i)} du texte," for i in range(1, 11))
    assert all(not l.startswith(("5 ", "10 ")) for l in sans_numeros_colles(livre).split("\n"))
    # Un nombre en tête d'une seule ligne n'est pas un numéro de ligne : il reste.
    assert sans_numeros_colles("1789 fut une année de révolution.\nLe peuple se leva.").startswith("1789 fut")


# ---------------------------------------------------------------- Texte français et texte anglais


def test_texte_francais_paragraphe_par_paragraphe_avec_pause():
    (el,) = elements_textes(VERSIONS, SECTIONS, [_texte()], REGLES, REGLAGES)
    assert el.genre == "texte" and el.table == "lesson_texts" and el.langue == "fr"
    assert len(el.morceaux) == 2 and el.pauses == (0, PAUSE_PARAGRAPHES_MS) and PAUSE_PARAGRAPHES_MS == 600
    assert el.ordre == (2, 3)
    assert el.chemin.startswith("L1/v1/texte-t1-") and el.chemin.endswith(".mp3")
    assert LISEZ not in el.texte_normalise  # « Lisez attentivement le texte. » est dit par la classe, pas dans le son du texte


def test_texte_anglais_lu_en_anglais():
    (el,) = elements_textes(VERSIONS, SECTIONS, [_texte(EN, lang="en")], REGLES, REGLAGES)
    assert el.langue == "en" and {l for _, l in el.morceaux} == {"en"} and el.pauses == (0, 600)
    # Sans langue : celle de la matière (ici l'anglais) ; même son, même empreinte.
    (el2,) = elements_textes(VERSIONS, SECTIONS, [_texte(EN)], REGLES, REGLAGES, langue="en")
    assert el2.empreinte == el.empreinte
    (el_fr,) = elements_textes(VERSIONS, SECTIONS, [_texte(EN)], REGLES, REGLAGES, langue="fr")
    assert el_fr.empreinte != el.empreinte  # changer de langue refait le son


def test_sans_lecture_pas_de_son_et_a_jour_pas_refait():
    assert elements_textes(VERSIONS, SECTIONS, [_texte(read_aloud=False)], REGLES, REGLAGES) == []
    (el,) = elements_textes(VERSIONS, SECTIONS, [_texte()], REGLES, REGLAGES)
    a_jour = _texte(audio_key="L1/v1/texte-t1-x.mp3", audio_text_hash=el.empreinte)
    assert elements_textes(VERSIONS, SECTIONS, [a_jour], REGLES, REGLAGES) == []
    assert elements_textes(VERSIONS, SECTIONS, [a_jour], REGLES, REGLAGES, forcer=frozenset({"t1"}))  # signalé : refait
    assert elements_textes([{**VERSIONS[0], "status": "brouillon"}], SECTIONS, [_texte()], REGLES, REGLAGES) == []


def test_empreinte_propre_aux_textes():
    """Jamais la même empreinte qu'une phrase de même texte : pas de réutilisation croisée."""
    (el,) = elements_textes(VERSIONS, SECTIONS, [_texte("Un texte assez long pour être un extrait.")], REGLES, REGLAGES)
    assert el.empreinte != preparer("Un texte assez long pour être un extrait.", "fr", REGLES, REGLAGES)[1]
    deux = _texte("Premier paragraphe du texte.\n\nSecond paragraphe du texte.")
    un = _texte("Premier paragraphe du texte.\nSecond paragraphe du texte.")
    assert elements_textes(VERSIONS, SECTIONS, [deux], REGLES, REGLAGES)[0].empreinte != elements_textes(VERSIONS, SECTIONS, [un], REGLES, REGLAGES)[0].empreinte


def test_tables_et_noms():
    assert TABLES["texte"] == "lesson_texts" and NOMS_GENRES["texte"] == "textes d’étude"
    assert "lesson_texts" in TABLES_OPTIONNELLES  # base pas encore à jour : le robot continue sans textes

    class SansTable:
        def lire_parmi(self, *a, **k):
            raise RuntimeError("table absente")

    assert lire_textes(SansTable(), ["s1"]) == [] and lire_textes(SansTable(), []) == []


def test_phrases_inchangees():
    """Les autres sons ne changent pas (aucun son refait à cause de cet ordre)."""
    phrase = {"id": "p1", "section_id": "s1", "sort_order": 1, "text": "Lis le texte.", "audio_key": None, "audio_text_hash": None}
    (el,) = elements_a_generer(VERSIONS, SECTIONS, [phrase], [], REGLES, REGLAGES)
    assert el.pauses == () and el.empreinte == preparer("Lis le texte.", "fr", REGLES, REGLAGES)[1]


# ---------------------------------------------------------------- Fabrication : 0,6 s entre deux paragraphes


def test_pause_de_0_6_s_entre_deux_paragraphes():
    s, appels = _synth()
    (el,) = elements_textes(VERSIONS, SECTIONS, [_texte()], REGLES, REGLAGES)
    res = s.generer_morceaux(el.morceaux_lus, el.pauses)
    assert [t for t, _ in appels][-1].startswith("Il salue")  # chaque paragraphe fabriqué à part
    zeros = np.flatnonzero(res.son == 0)
    # Une suite d'au moins 600 zéros (sr = 1000 : 600 ms) entre les deux paragraphes.
    suites = np.split(zeros, np.flatnonzero(np.diff(zeros) != 1) + 1)
    assert max(len(x) for x in suites) >= 600
    sans = s.generer_morceaux(el.morceaux_lus)  # sans pauses : 120 ms comme avant
    assert len(res.son) - len(sans.son) == 600 - 120


# ---------------------------------------------------------------- Journaux : aucun texte


def test_aucun_texte_dans_les_journaux():
    (el,) = elements_textes(VERSIONS, SECTIONS, [_texte()], REGLES, REGLAGES)
    ligne = ligne_douteuse(el, ("à écouter",), "le fleuve coule")
    assert SANS_EXTRAIT in ligne and "fleuve" not in ligne and "t1" in ligne


def test_texte_actuel_relu_dans_la_base():
    (el,) = elements_textes(VERSIONS, SECTIONS, [_texte()], REGLES, REGLAGES)
    assert texte_actuel(None, el, _texte(), REGLES) == el.texte_normalise
    assert texte_actuel(None, el, _texte(FR + "\n\nUn ajout."), REGLES) != el.texte_normalise
