"""Ordre n° 54 (base n° 44) — un son par étape de chaque tracé (lesson_figures.step_audio)."""
import generer
from generer import COLONNES_FIGURES, appliquer_etape, tous_reussis
from mbeta.selection import NOMS_GENRES, TABLES, elements_a_generer, elements_etapes
from mbeta.texte import charger_regles, charger_reglages

REGLES = charger_regles()
REGLAGES = charger_reglages()
V = [{"id": "vp", "lesson_id": "L1", "status": "publie"}]
S = [{"id": "s1", "version_id": "vp", "sort_order": 1}]
DITS = ["On place le point A.", "On place le point B.", "On trace la droite (AB)."]


def trace(sons=None, lang=None, dits=DITS):
    return {"id": "t1", "section_id": "s1", "sort_order": 2, "kind": "trace", "caption": "Fonction affine", "spoken_text": None, "lang": lang,
            "audio_key": None, "audio_text_hash": None, "spec": {"repere": {}, "etapes": [{"dit": d, "objets": []} for d in dits]}, "step_audio": sons}


def test_genre_etape():
    assert TABLES["etape"] == "lesson_figures" and NOMS_GENRES["etape"] == "étapes de tracés"
    assert "kind" in COLONNES_FIGURES and "spec" in COLONNES_FIGURES and "step_audio" in COLONNES_FIGURES


def test_un_son_par_etape_et_pas_de_son_global():
    els = elements_etapes(V, S, [trace()], REGLES, REGLAGES)
    assert [(e.genre, e.id, e.etape) for e in els] == [("etape", "t1", 0), ("etape", "t1", 1), ("etape", "t1", 2)]
    assert els[0].chemin.startswith("L1/vp/etape-t1-0-") and els[2].chemin.startswith("L1/vp/etape-t1-2-")
    assert els[0].texte == "On place le point A."
    # La légende d'un tracé n'a pas de son « figure ».
    assert elements_a_generer(V, S, [], [], REGLES, REGLAGES, figures=[trace()]) == []


def test_seules_les_etapes_modifiees_sont_refaites():
    faits = elements_etapes(V, S, [trace()], REGLES, REGLAGES)
    sons = [{"hash": e.empreinte, "key": e.chemin} for e in faits]
    assert elements_etapes(V, S, [trace(sons)], REGLES, REGLAGES) == []
    modifie = elements_etapes(V, S, [trace(sons, dits=[DITS[0], "On place le point B de coordonnées 2 et 5.", DITS[2]])], REGLES, REGLAGES)
    assert [e.etape for e in modifie] == [1] and modifie[0].ancien_audio_key == sons[1]["key"]
    # Une étape ajoutée à la fin : seulement elle.
    assert [e.etape for e in elements_etapes(V, S, [trace(sons, dits=[*DITS, "Voilà."])], REGLES, REGLAGES)] == [3]


def test_signalement_du_trace_refait_toutes_les_etapes():
    faits = elements_etapes(V, S, [trace()], REGLES, REGLAGES)
    sons = [{"hash": e.empreinte, "key": e.chemin} for e in faits]
    assert [e.etape for e in elements_etapes(V, S, [trace(sons)], REGLES, REGLAGES, frozenset({"t1"}))] == [0, 1, 2]
    # Le signalement n'est marqué refait que si toutes les étapes ont réussi.
    assert tous_reussis(["t1", "t1"], {"t1": 3}) == []
    assert tous_reussis(["p1", "t1", "t1", "t1"], {"t1": 3}) == ["p1", "t1", "t1", "t1"]


def test_langue_de_la_figure_sinon_de_la_matiere():
    assert {e.langue for e in elements_etapes(V, S, [trace()], REGLES, REGLAGES, langue="en")} == {"en"}
    assert {e.langue for e in elements_etapes(V, S, [trace(lang="fr")], REGLES, REGLAGES, langue="en")} == {"fr"}


def test_mode_controle_reecoute_les_etapes():
    faits = elements_etapes(V, S, [trace()], REGLES, REGLAGES)
    sons = [{"hash": e.empreinte, "key": e.chemin} for e in faits]
    tout = elements_etapes(V, S, [trace(sons)], REGLES, REGLAGES, generer._Tout())
    assert [e.ancien_audio_key for e in generer.sons_a_controler(tout)] == [s["key"] for s in sons]


class Base:
    def __init__(self, ligne):
        self.ligne = ligne
        self.modifs = []
        self.effaces = []

    def lire(self, table, colonnes, filtre):
        return [self.ligne] if self.ligne else []

    def modifier(self, table, id_, valeurs):
        self.modifs.append((table, id_, valeurs))
        self.ligne = {**self.ligne, **valeurs}
        return [self.ligne]

    def effacer(self, bucket, cles):
        self.effaces += cles

    def utilise(self, table, cle):
        return False


def test_rangement_dans_step_audio():
    els = elements_etapes(V, S, [trace([{"hash": "vieux", "key": "L1/vp/etape-t1-1-ancien.mp3"}])], REGLES, REGLAGES)
    b = Base(trace([{"hash": None, "key": None}, {"hash": "vieux", "key": "L1/vp/etape-t1-1-ancien.mp3"}]))
    assert appliquer_etape(b, els[1], els[1].chemin, REGLES)
    sons = b.modifs[-1][2]["step_audio"]
    assert len(sons) == 3 and sons[1] == {"hash": els[1].empreinte, "key": els[1].chemin} and sons[2] == {"hash": None, "key": None}
    assert b.effaces == ["L1/vp/etape-t1-1-ancien.mp3"]
    # Texte changé pendant la fabrication : le son est rangé sans empreinte (refait au prochain passage).
    b2 = Base(trace(dits=[DITS[0], DITS[1], "Autre phrase."]))
    assert appliquer_etape(b2, els[2], els[2].chemin, REGLES)
    assert b2.modifs[-1][2]["step_audio"][2] == {"hash": None, "key": els[2].chemin}
    # Étape retirée entre-temps : rien n'est rangé.
    assert not appliquer_etape(Base(trace(dits=DITS[:1])), els[2], els[2].chemin, REGLES)
