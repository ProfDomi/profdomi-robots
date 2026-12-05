"""Ordre n° 53 (base n° 43) — la voix lit la description des images (type « figure », table lesson_figures)."""
from generer import lire_figures, TABLES_OPTIONNELLES
from mbeta.selection import NOMS_GENRES, TABLES, chemin_fichier, elements_a_generer, texte_lu
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser
from mbeta.textes_lus import texte_figure

REGLES = charger_regles()
REGLAGES = charger_reglages()
V = [{"id": "vp", "lesson_id": "L1", "status": "publie"}, {"id": "vb", "lesson_id": "L2", "status": "brouillon"}]
S = [{"id": "s1", "version_id": "vp", "sort_order": 1}, {"id": "s2", "version_id": "vb", "sort_order": 1}]


def fig(id_, section="s1", caption=None, spoken=None, ordre=1, key=None, hash_=None, lang=None):
    return {"id": id_, "section_id": section, "sort_order": ordre, "caption": caption, "spoken_text": spoken, "lang": lang, "audio_key": key, "audio_text_hash": hash_}


def test_type_figure_et_table():
    assert TABLES["figure"] == "lesson_figures"
    assert NOMS_GENRES["figure"] == "images"
    assert "lesson_figures" in TABLES_OPTIONNELLES  # base pas encore à jour : le robot continue sans images


def test_description_sinon_legende():
    assert texte_figure({"spoken_text": "Le schéma montre une cellule animale.", "caption": "Cellule"}) == "Le schéma montre une cellule animale."
    assert texte_figure({"spoken_text": "  ", "caption": "Circuit en série"}) == "Circuit en série"
    assert texte_figure({}) == ""
    assert texte_lu("figure", {"spoken_text": None, "caption": "Carte de la Côte d'Ivoire"}) == "Carte de la Côte d'Ivoire"


def test_elements_figures_meme_empreinte_meme_dossier():
    texte = "Le schéma montre une cellule animale : au centre, le noyau."
    phrase = {"id": "p1", "section_id": "s1", "sort_order": 1, "text": texte, "spoken_text": None, "audio_key": None, "audio_text_hash": None}
    els = {e.id: e for e in elements_a_generer(V, S, [phrase], [], REGLES, REGLAGES, figures=[
        fig("f1", spoken=texte, caption="Une cellule"),
        fig("f2", caption="Circuit en série", ordre=2),
        fig("f-vide"),  # ni légende ni description : rien à dire
        fig("f-brouillon", section="s2", caption="Brouillon : pas de voix"),
    ])}
    assert set(els) == {"p1", "f1", "f2"}
    f1 = els["f1"]
    assert f1.genre == "figure" and f1.table == "lesson_figures"
    assert f1.texte == texte and f1.empreinte == els["p1"].empreinte  # même texte, même empreinte que les phrases
    assert f1.chemin == chemin_fichier("L1", "vp", "figure", "f1", f1.empreinte) and f1.chemin.startswith("L1/vp/figure-f1-")
    assert els["f2"].texte == "Circuit en série"


def test_son_a_jour_ou_signale():
    h = empreinte(normaliser("Circuit en série", REGLES), REGLAGES)
    a_jour = fig("f2", caption="Circuit en série", key="L1/vp/figure-f2-x.mp3", hash_=h)
    assert elements_a_generer(V, S, [], [], REGLES, REGLAGES, figures=[a_jour]) == []
    # Signalé (« ⚑ Signaler ce son », type figure) : refait comme les autres.
    refait = elements_a_generer(V, S, [], [], REGLES, REGLAGES, frozenset({"f2"}), figures=[a_jour])
    assert [e.id for e in refait] == ["f2"]


def test_langue_de_l_element_sinon_de_la_matiere():
    els = {e.id: e for e in elements_a_generer(V, S, [], [], REGLES, REGLAGES, langue="en", figures=[fig("fa", caption="The water cycle"), fig("fb", caption="Le cycle", lang="fr")])}
    assert els["fa"].langue == "en" and els["fb"].langue == "fr"


class FausseBase:
    def __init__(self, panne=False):
        self.panne = panne
        self.demandes = []

    def lire_parmi(self, table, select, colonne, valeurs):
        self.demandes.append((table, select, colonne, list(valeurs)))
        if self.panne:
            raise RuntimeError("relation lesson_figures absente")
        return [fig("f1", caption="Une cellule")]


def test_lecture_des_figures():
    b = FausseBase()
    assert [f["id"] for f in lire_figures(b, ["s1"])] == ["f1"]
    assert b.demandes[0][0] == "lesson_figures" and "spoken_text" in b.demandes[0][1] and "caption" in b.demandes[0][1]
    assert lire_figures(FausseBase(panne=True), ["s1"]) == []
    assert lire_figures(FausseBase(), []) == []
