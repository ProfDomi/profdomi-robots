"""Ordre n° 55 (base n° 45) — le robot de la voix connaît son budget de minutes GitHub."""
import time

import generer
from mbeta.budget import DUREE_MAX_S, MINUTES_CONTROLE, MSG_BUDGET, SEUIL, Budget, duree_passage, ecrire_progres, lire_budget, lire_progres
from mbeta.rapport import Bilan
from mbeta.selection import Element
from mbeta.texte import charger_reglages


class Base:
    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.appels = 0

    def appeler(self, fonction, args=None):
        assert fonction == "actions_budget"
        self.appels += 1
        r = self.reponses[min(self.appels - 1, len(self.reponses) - 1)]
        if isinstance(r, Exception):
            raise r
        return r


def test_seuil_85_pour_cent_et_300_minutes_pour_le_controle():
    assert SEUIL == 0.85 and MINUTES_CONTROLE == 300 and DUREE_MAX_S == 45 * 60
    assert not Budget(1699, 2000).atteint and Budget(1700, 2000).atteint
    assert Budget(1640, 2000).restant == 360 and Budget(1640, 2000).controle_permis
    assert not Budget(1701, 2000).controle_permis  # budget atteint
    assert not Budget(1710, 2000).controle_permis
    assert Budget(1690, 2000).controle_permis  # 310 minutes restantes, sous les 85 %
    assert Budget(1600, 1900).restant == 300 and Budget(1600, 1900).controle_permis
    assert not Budget(1601, 1900).controle_permis
    assert MSG_BUDGET == "Budget de minutes GitHub atteint : reprise le 1er du mois."


def test_lecture_d_actions_budget():
    assert lire_budget(Base([{"utilisees": 1640, "limite": 2000}])) == Budget(1640, 2000)
    assert lire_budget(Base([[{"utilisees": "12", "limite": "2000"}]])) == Budget(12, 2000)
    assert lire_budget(Base([RuntimeError("fonction absente")])) is None  # base pas à jour : on continue
    assert lire_budget(Base([None])) is None


def test_un_passage_dure_45_minutes_au_plus():
    assert duree_passage(5) == 45 * 60
    assert duree_passage(0.5) == 30 * 60


def test_budget_atteint_au_debut_aucun_son_et_signalements_en_attente(monkeypatch):
    publie, marques = [], []
    monkeypatch.setattr(generer, "connexion", lambda: Base([{"utilisees": 1750, "limite": 2000}]))
    monkeypatch.setattr(generer, "publier", publie.append)
    monkeypatch.setattr(generer, "ids_signales", lambda sb: marques.append("lu") or frozenset({"p1"}))
    monkeypatch.setattr(generer, "marquer_refaits", lambda sb, ids: marques.append(ids) or True)
    monkeypatch.setattr(generer, "collecter", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ne doit pas fabriquer")))
    assert generer.generer(5) == 0
    assert any(MSG_BUDGET in t for t in publie)
    assert marques == []  # rien de lu ni de marqué : les signalements restent en attente


def test_compte_rendu_budget():
    b = Bilan(generes=3, budget_atteint=True, arret_temps=True)
    assert MSG_BUDGET in b.texte() and "Arrêt volontaire" not in b.texte()
    assert "45 minutes au plus" in Bilan(arret_temps=True).texte()


class FausseEcoute:
    def __init__(self):
        self.nombre, self.temps_s, self.modele_nom = 0, 0.0, "small"

    def transcrire_fichier(self, chemin, langue):
        self.nombre += 1
        return "Phrase."


def test_mode_controle_reprend_la_ou_il_s_etait_arrete(tmp_path):
    el = lambda i: Element("phrase", i, "l", "v", "publie", "Phrase.", "Phrase.", "e" + i, f"a/{i}.mp3", (1, 1))  # noqa: E731
    elements = [el(f"p{i}") for i in range(5)]
    fichier = tmp_path / "progres.json"
    faits = lire_progres(fichier)
    lus = []
    # 1er passage : arrêté après le temps permis (fin déjà passée au 3e son).
    horloge = iter([0, 0, 0, 10**9, 10**9])
    real = time.monotonic
    time.monotonic = lambda: next(horloge, 10**9)  # type: ignore[assignment]
    try:
        generer.controler(None, elements, FausseEcoute(), charger_reglages(), lambda c: lus.append(c) or c, faits, fin=1)
    finally:
        time.monotonic = real  # type: ignore[assignment]
    ecrire_progres(faits, fichier)
    assert lus == ["a/p0.mp3", "a/p1.mp3", "a/p2.mp3"]
    # 2e passage : seulement les sons pas encore réécoutés.
    faits2 = lire_progres(fichier)
    lus2 = []
    generer.controler(None, elements, FausseEcoute(), charger_reglages(), lambda c: lus2.append(c) or c, faits2)
    assert lus2 == ["a/p3.mp3", "a/p4.mp3"] and len(faits2) == 5


def test_le_mode_controle_ne_demarre_pas_sans_300_minutes(monkeypatch):
    sorties, publie = {}, []
    monkeypatch.setattr(generer, "sortie_github", lambda k, v: sorties.__setitem__(k, v))
    monkeypatch.setattr(generer, "publier", publie.append)
    monkeypatch.setattr(generer, "connexion", lambda: Base([{"utilisees": 1650, "limite": 2000}]))
    assert generer.verifier_controle() == 0 and sorties["a_faire"] == "true"
    monkeypatch.setattr(generer, "connexion", lambda: Base([{"utilisees": 1710, "limite": 2000}]))
    generer.verifier_controle()
    assert sorties["a_faire"] == "false" and MSG_BUDGET in publie[-1]
    monkeypatch.setattr(generer, "connexion", lambda: Base([{"utilisees": 1610, "limite": 1900}]))
    generer.verifier_controle()
    assert sorties["a_faire"] == "false" and "moins de 300 minutes" in publie[-1]
