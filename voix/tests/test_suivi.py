"""Ordre n° 50 — suivi des robots : job_run_log (voix, courriels), minutes, alertes, nettoyage des fichiers."""
import json
from datetime import datetime, timezone

from mbeta.rapport import noter_sons
from suivi import entretien, journal, main, minutes_facturees, nettoyer, statut_de


class FausseBase:
    def __init__(self, fichiers=None, absents=(), panne_bucket=None, alertes=2, panne_alertes=False):
        self.appels, self.effaces = [], []
        self.fichiers, self.absents, self.panne_bucket = fichiers or [], set(absents), panne_bucket
        self.alertes, self.panne_alertes = alertes, panne_alertes

    def rpc(self, fonction, args):
        self.appels.append((fonction, args))
        if fonction == "storage_cleanup_next":
            return self.fichiers
        if fonction == "usage_check_alerts":
            if self.panne_alertes:
                raise RuntimeError("usage_check_alerts : 500")
            return self.alertes
        return None

    def effacer(self, bucket, chemins):
        if bucket == self.panne_bucket:
            return False
        # Un fichier déjà absent n'est pas une erreur : la suppression réussit quand même.
        self.effaces += [(bucket, c) for c in chemins if c not in self.absents]
        return True


T0 = datetime(2026, 11, 29, 10, 7, 0, tzinfo=timezone.utc)


def test_minutes_arrondies_a_la_minute_au_dessus():
    assert minutes_facturees("2026-11-29T10:07:00Z", T0.replace(second=20)) == 1  # 20 s → 1 min
    assert minutes_facturees(T0, T0.replace(minute=9, second=1)) == 3  # 2 min 1 s → 3 min
    assert minutes_facturees(T0, T0.replace(minute=9)) == 2
    assert minutes_facturees(T0, T0) == 1  # au moins 1 minute


def test_statut_du_passage():
    assert statut_de("success", 12) == "ok"
    assert statut_de("success", 0) == "rien"
    assert statut_de("failure", 3) == "erreur" and statut_de("cancelled", 0) == "erreur"
    assert statut_de("skipped", 0) == "rien"


def test_job_run_log_voix_et_courriels():
    b = FausseBase()
    journal(b, "voix", "2026-11-29T10:07:00Z", 42, 130, "ok", {"note": "generation"})
    journal(b, "courriels", "2026-11-29T11:07:00Z", 1, 0, "rien")
    assert b.appels == [
        ("job_run_log", {"p_job": "voix", "p_started": "2026-11-29T10:07:00+00:00", "p_minutes": 42, "p_items": 130, "p_status": "ok", "p_details": {"note": "generation"}}),
        ("job_run_log", {"p_job": "courriels", "p_started": "2026-11-29T11:07:00+00:00", "p_minutes": 1, "p_items": 0, "p_status": "rien", "p_details": {}}),
    ]


def test_nettoyage_des_fichiers_avec_un_fichier_absent():
    fichiers = [
        {"id": 1, "bucket": "copies", "path": "u1/page-1.jpg"},
        {"id": 2, "bucket": "copies", "path": "u1/page-2.jpg"},  # déjà absent du stockage
        {"id": 3, "bucket": "videos", "path": "l1/video.mp4"},
        {"id": 4, "bucket": "portraits", "path": "x.webp"},  # le stockage refuse : il reste en file
    ]
    b = FausseBase(fichiers, absents={"u1/page-2.jpg"}, panne_bucket="portraits")
    assert nettoyer(b) == (3, 1)
    assert b.appels[0] == ("storage_cleanup_next", {"p_limit": 200})
    assert b.appels[-1] == ("storage_cleanup_done", {"p_ids": [1, 2, 3]})  # l'absent compte comme effacé
    assert b.effaces == [("copies", "u1/page-1.jpg"), ("videos", "l1/video.mp4")]
    vide = FausseBase([])
    assert nettoyer(vide) == (0, 0) and [a for a, _ in vide.appels] == ["storage_cleanup_next"]


def test_usage_check_alerts_puis_nettoyage_meme_en_panne():
    b = FausseBase([{"id": 9, "bucket": "copies", "path": "a.jpg"}])
    # Ordre n° 92 : + le nettoyage du seau « publicite » (promo_storage_cleanup), après les deux autres.
    assert entretien(b) == {"alertes": 2, "effaces": 1, "echecs": 0, "publicite_effaces": 0, "publicite_echecs": 0}
    assert [a for a, _ in b.appels] == ["usage_check_alerts", "storage_cleanup_next", "storage_cleanup_done", "promo_storage_cleanup"]
    p = FausseBase([], panne_alertes=True)
    r = entretien(p)
    assert "alertes_erreur" in r and r["effaces"] == 0  # le nettoyage a quand même lieu


def test_jamais_d_echec_du_robot(monkeypatch, capsys):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    assert main(["journal", "--job", "courriels", "--debut", "2026-11-29T10:07:00Z", "--items", "3"]) == 0
    monkeypatch.setenv("SUPABASE_URL", "https://exemple.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "cle-factice")
    assert main(["entretien"]) == 0  # réseau injoignable : noté « non noté », code 0
    assert "cle-factice" not in capsys.readouterr().out


def test_nombre_de_sons_ecrit_pour_le_journal(tmp_path, monkeypatch):
    f = tmp_path / "passage.json"
    monkeypatch.setenv("VOIX_PASSAGE", str(f))
    noter_sons(17)
    assert json.loads(f.read_text()) == {"sons": 17}
