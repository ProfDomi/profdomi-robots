"""Ordre n° 56 — les robots dans le dépôt public : minutes comptées à 0, durée réelle dans les détails, pas de budget, 5 h 30."""
from pathlib import Path

import pytest
import yaml

from mbeta.budget import DUREE_MAX_PUBLIC_S, DUREE_MAX_S, duree_passage, lire_budget
from suivi import journal, signe_de_vie

RACINE = Path(__file__).resolve().parents[2]


class Base:
    def __init__(self):
        self.appels = []

    def rpc(self, fonction, args):
        self.appels.append((fonction, args))
        return {}

    def appeler(self, fonction, args=None):
        raise AssertionError("le budget ne doit pas être lu dans le dépôt public")


def test_journal_du_depot_public(monkeypatch):
    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    b = Base()
    journal(b, "voix", "2026-12-05T10:00:00Z", 37, 12, "ok", {"note": "generation"})
    assert b.appels == [("job_run_log", {"p_job": "voix", "p_started": "2026-12-05T10:00:00+00:00", "p_minutes": 0, "p_items": 12, "p_status": "ok",
                                         "p_details": {"note": "generation", "minutes_reelles": 37, "depot": "public"}})]


def test_journal_ailleurs_inchange(monkeypatch):
    monkeypatch.delenv("ROBOTS_DEPOT", raising=False)
    b = Base()
    journal(b, "video", "2026-12-05T10:00:00Z", 4, 1, "ok")
    assert b.appels[0][1]["p_minutes"] == 4 and b.appels[0][1]["p_details"] == {}


def test_pas_de_budget_et_5_h_30(monkeypatch):
    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    assert lire_budget(Base()) is None
    assert duree_passage(10) == DUREE_MAX_PUBLIC_S == 5.5 * 3600
    assert duree_passage(1) == 3600
    monkeypatch.delenv("ROBOTS_DEPOT")
    assert duree_passage(10) == DUREE_MAX_S


def test_signe_de_vie():
    b = Base()
    assert signe_de_vie(b) and b.appels == [("courriels_status", {})]


FLUX = sorted((RACINE / ".github" / "workflows").glob("*.yml"))


@pytest.mark.skipif(not FLUX, reason="flux absents")
def test_flux_surs():
    """Déclencheurs sûrs, lecture seule par défaut, actions épinglées par SHA."""
    noms = {f.name for f in FLUX}
    assert {"voix.yml", "video.yml", "entretien.yml", "tests.yml", "garder-actif.yml"} <= noms
    for f in FLUX:
        texte = f.read_text(encoding="utf-8")
        d = yaml.safe_load(texte)
        declencheurs = d.get("on", d.get(True))
        assert set(declencheurs) <= {"schedule", "workflow_dispatch", "push"}, f.name
        assert "pull_request" not in texte
        if "push" in declencheurs:
            assert declencheurs["push"] == {"branches": ["main"]}, f.name
        assert d["permissions"] == {"contents": "read"}, f.name
        for ligne in texte.splitlines():
            if "uses:" in ligne:
                ref = ligne.split("uses:")[1].split("#")[0].strip()
                assert len(ref.split("@")[1]) == 40, f"{f.name} : {ref} doit être épinglé par SHA"
    voix = yaml.safe_load((RACINE / ".github/workflows/voix.yml").read_text(encoding="utf-8"))
    assert voix["concurrency"] == {"group": "voix", "cancel-in-progress": False}
    assert voix["jobs"]["generer"]["timeout-minutes"] == 350
    assert voix["env"]["ROBOTS_DEPOT"] == "public"
    actif = yaml.safe_load((RACINE / ".github/workflows/garder-actif.yml").read_text(encoding="utf-8"))
    assert actif["jobs"]["reactiver"]["permissions"] == {"actions": "write"}


def test_aucun_texte_de_lecon_dans_les_journaux_publics(monkeypatch):
    from generer import ligne_douteuse
    from mbeta.ecoute import MASQUE, apercu
    from mbeta.selection import Element

    el = Element("phrase", "p1", "l", "v", "publie", "La conscience morale juge nos actes.", "La conscience morale juge nos actes.", "e", "k", (1, 1))
    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    ligne = ligne_douteuse(el, ("ecoute",), "la conscience mort al")
    assert "conscience" not in ligne and MASQUE in ligne and "`p1`" in ligne
    monkeypatch.delenv("ROBOTS_DEPOT")
    assert apercu("La conscience morale") == "La conscience morale"
