"""Ordre n° 92 (complément, base n° 77) — l'entretien appelle promo_storage_cleanup() puis efface les fichiers renvoyés
du seau « publicite ». Les journaux n'affichent que des nombres."""
import suivi
from suivi import BUCKET_PUBLICITE, cles_publicite, entretien, main, nettoyer_publicite


class FausseBase:
    def __init__(self, reponse=None, panne=False, refus_lot=None):
        self.appels, self.effaces, self.lots = [], [], []
        self.reponse, self.panne, self.refus_lot = reponse, panne, refus_lot

    def rpc(self, fonction, args):
        self.appels.append((fonction, args))
        if fonction == "promo_storage_cleanup":
            if self.panne:
                raise RuntimeError("promo_storage_cleanup : 500 sorties/v1.mp4")
            return self.reponse
        if fonction == "usage_check_alerts":
            return 0
        return []

    def effacer(self, bucket, chemins):
        self.lots.append((bucket, list(chemins)))
        if self.refus_lot is not None and len(self.lots) - 1 == self.refus_lot:
            return False
        self.effaces += [(bucket, c) for c in chemins]
        return True


def test_formes_de_reponse():
    assert cles_publicite({"keys": ["sorties/v1.mp4", "medias/v1/a.jpg"]}) == ["sorties/v1.mp4", "medias/v1/a.jpg"]
    assert cles_publicite([{"keys": ["sons/s1.mp3"]}]) == ["sons/s1.mp3"]
    assert cles_publicite(["a.mp4", "a.mp4", "", None]) == ["a.mp4"]
    assert cles_publicite([{"key": "x/1.jpg"}, {"path": "y/2.mp3"}]) == ["x/1.jpg", "y/2.mp3"]
    assert cles_publicite(None) == [] and cles_publicite({"keys": None}) == []
    # Jamais de chemin absolu ni de remontée.
    assert cles_publicite(["/etc/x", "../autre/seau", "medias/../x", "ok/1.mp4"]) == ["ok/1.mp4"]


def test_trois_lignes_de_la_base_77_sont_reunies():
    # promo_storage_cleanup() renvoie une ligne {video_id, keys} par vidéo : toutes les clés sont effacées.
    reponse = [
        {"video_id": "v1", "keys": ["sorties/v1.mp4"]},
        {"video_id": "v2", "keys": ["medias/v2/s1-1.jpg", "voix/v2/s2-1.webm", "sons/s3.mp3"]},
        {"video_id": "v3", "keys": ["musique/v3/1.mp3", "medias/v3/s1-1.mp4"]},
    ]
    assert cles_publicite(reponse) == ["sorties/v1.mp4", "medias/v2/s1-1.jpg", "voix/v2/s2-1.webm", "sons/s3.mp3",
                                       "musique/v3/1.mp3", "medias/v3/s1-1.mp4"]
    b = FausseBase(reponse)
    assert nettoyer_publicite(b) == (6, 0)
    assert [c for _, c in b.effaces] == cles_publicite(reponse)
    assert {bk for bk, _ in b.effaces} == {"publicite"}
    # Une ligne sans clé, des clés nulles ou en double ne gênent pas.
    assert cles_publicite([{"video_id": "v1", "keys": None}, {"video_id": "v2", "keys": ["a.mp4", "a.mp4"]},
                           {"video_id": "v3", "keys": []}]) == ["a.mp4"]


def test_efface_dans_publicite_apres_l_appel():
    b = FausseBase([{"video_id": "v1", "keys": ["sorties/v1.mp4", "medias/v1/s1-1.jpg", "voix/v1/s2-1.webm", "musique/v1/1.mp3", "sons/s1.mp3"]}])
    assert nettoyer_publicite(b) == (5, 0)
    assert b.appels == [("promo_storage_cleanup", {})]
    assert {bk for bk, _ in b.effaces} == {BUCKET_PUBLICITE} == {"publicite"}
    assert [c for _, c in b.effaces][0] == "sorties/v1.mp4"


def test_par_lots_et_lot_refuse():
    cles = [f"medias/v1/{i}.jpg" for i in range(250)]
    b = FausseBase([{"video_id": "v1", "keys": cles[:120]}, {"video_id": "v2", "keys": cles[120:]}], refus_lot=1)
    assert nettoyer_publicite(b) == (150, 100)
    assert [len(l) for _, l in b.lots] == [100, 100, 50]


def test_rien_a_effacer():
    b = FausseBase([])
    assert nettoyer_publicite(b) == (0, 0)
    assert b.lots == []


def test_entretien_continue_si_la_fonction_manque():
    b = FausseBase(panne=True)
    r = entretien(b)
    assert r["publicite_erreur"] == "RuntimeError"  # le type seulement, jamais le message
    assert "sorties" not in repr(r)
    assert ("usage_check_alerts", {}) in b.appels and ("storage_cleanup_next", {"p_limit": 200}) in b.appels


def test_journal_sans_chemin(monkeypatch, capsys):
    b = FausseBase({"keys": ["sorties/Rentree-Awa-Kone.mp4", "medias/v1/a.jpg"]})
    monkeypatch.setenv("SUPABASE_URL", "https://faux.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "cle")
    monkeypatch.setattr(suivi, "Supabase", lambda url, cle: b)
    assert main(["entretien"]) == 0
    sortie = capsys.readouterr().out
    assert "Publicité : 2 fichier(s) effacé(s), 0 en échec." in sortie
    assert "Awa" not in sortie and "sorties/" not in sortie and "medias/" not in sortie


def test_journal_panne(monkeypatch, capsys):
    monkeypatch.setenv("SUPABASE_URL", "https://faux.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "cle")
    monkeypatch.setattr(suivi, "Supabase", lambda url, cle: FausseBase(panne=True))
    assert main(["entretien"]) == 0
    out = capsys.readouterr().out
    assert "Publicité : 0 fichier(s) effacé(s), 0 en échec ; nettoyage non fait." in out and "sorties" not in out
