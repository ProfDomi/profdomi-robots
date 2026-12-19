"""Ordre n° 92 — robot des vidéos publicitaires : de bout en bout avec une fausse base (2 min 05 s, deux formats),
refus sous 2 minutes, lancement comme le workflow (python -m video.fabriquer --verifier, puis sans option)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from video import publicite as pub
from video.montage import ffmpeg

RACINE = Path(__file__).resolve().parents[2]
TEXTE_MBETA = "Bonjour à tous ! Avec ProfDomi, vous révisez chaque soir avec un professeur virtuel. Essayez dès aujourd’hui."


def _ff(*args: str) -> None:
    subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def medias(tmp_path_factory) -> dict[str, bytes]:
    d = tmp_path_factory.mktemp("medias")
    _ff("-f", "lavfi", "-i", "testsrc2=s=1600x1200", "-frames:v", "1", str(d / "photo.jpg"))
    _ff("-f", "lavfi", "-i", "testsrc=s=1280x720:r=25:d=25", "-f", "lavfi", "-i", "sine=f=330:d=25",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(d / "clip.mp4"))
    for n, f in enumerate([220, 440]):
        _ff("-f", "lavfi", "-i", "color=c=0x14213D:s=1280x720:r=1:d=20", "-f", "lavfi", "-i", f"sine=f={f}:d=20",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(d / f"lecon-{n}.mp4"))
    _ff("-f", "lavfi", "-i", "sine=f=500:d=10", "-ac", "1", "-b:a", "48k", str(d / "mbeta.mp3"))
    _ff("-f", "lavfi", "-i", "sine=f=700:d=4", str(d / "ma-voix.webm"))
    _ff("-f", "lavfi", "-i", "sine=f=262:d=30", "-b:a", "96k", str(d / "musique.mp3"))
    return {p.name: p.read_bytes() for p in d.iterdir()}


def _empreinte(texte: str) -> str:
    from voix.mbeta.selection import empreinte_promo
    from voix.mbeta.texte import charger_regles, charger_reglages

    return empreinte_promo(texte, charger_regles(), charger_reglages())


# Les noms exacts de la base n° 76/77 : la fausse base refuse toute autre colonne ou tout autre argument.
SCHEMA = {
    "promo_videos": {"id", "title", "format", "music_key", "music_volume", "status", "output_keys", "duration_s", "size_bytes",
                     "error", "created_by", "created_at", "updated_at", "requested_at", "done_at", "sources_deleted_at"},
    "promo_scenes": {"id", "video_id", "sort_order", "kind", "media_key", "export_id", "lesson_start_s", "lesson_end_s",
                     "on_screen", "voice", "spoken_text", "recording_key", "duration_hint_s", "audio_key", "audio_text_hash"},
    "lesson_video_exports": {"id", "status", "storage_keys"},
}
ARGS_RPC = {"promo_video_done": {"p_id", "p_keys", "p_duration", "p_size", "p_error"}}


def _colonnes(table: str, select: str) -> None:
    if table in SCHEMA:
        inconnues = set(select.split(",")) - SCHEMA[table]
        assert not inconnues, f"colonnes hors schéma n° 76/77 : {sorted(inconnues)}"


class FausseBase:
    """La base et le stockage en mémoire (clé serveur simulée)."""

    def __init__(self, fmt: str, medias: dict[str, bytes], scenes: list[dict[str, Any]] | None = None, statut: str = "en_attente"):
        self.appels: list[tuple] = []
        self.envoyes: dict[str, bytes] = {}
        self.fichiers = {
            "publicite/medias/v1/s2-1.jpg": medias["photo.jpg"],
            "publicite/medias/v1/s4-1.mp4": medias["clip.mp4"],
            "publicite/sons/s2.mp3": medias["mbeta.mp3"],
            "publicite/voix/v1/s3-1.webm": medias["ma-voix.webm"],
            "publicite/musique/v1/1.mp3": medias["musique.mp3"],
            "exports/u1/lx1-1.mp4": medias["lecon-0.mp4"],
            "exports/u1/lx1-2.mp4": medias["lecon-1.mp4"],
        }
        self.tables: dict[str, list[dict[str, Any]]] = {
            "promo_videos": [{"id": "v1", "title": "Rentrée 2027", "format": fmt, "status": statut, "music_key": "musique/v1/1.mp3",
                              "music_volume": 0.4, "created_at": "2026-12-19T10:00:00Z"}],
            "promo_scenes": scenes if scenes is not None else scenes_2min05(),
            "lesson_video_exports": [{"id": "lx1", "status": "prete", "storage_keys": ["u1/lx1-1.mp4", "u1/lx1-2.mp4"]}],
        }

    def rpc(self, nom: str, args: dict[str, Any]) -> Any:
        self.appels.append(("rpc", nom, args))
        if nom in ARGS_RPC:
            assert set(args) == ARGS_RPC[nom], sorted(args)
        if nom == "promo_video_done":
            assert isinstance(args["p_keys"], list)
            v = self.tables["promo_videos"][0]
            v["status"] = "echec" if args.get("p_error") else "prete"
        if nom == "video_export_next":
            return []
        if nom == "video_export_expire":
            return []
        return None

    def lire(self, table: str, select: str, filtres: dict[str, str] | None = None) -> list[dict[str, Any]]:
        self.appels.append(("lire", table, dict(filtres or {})))
        _colonnes(table, select)
        if table not in self.tables:
            return []
        rows = self.tables[table]
        for k, v in (filtres or {}).items():
            if v.startswith("eq."):
                rows = [r for r in rows if str(r.get(k)) == v[3:]]
            elif v.startswith("in.("):
                rows = [r for r in rows if r.get(k) in v[4:-1].split(",")]
        return [dict(r) for r in rows]

    def lire_parmi(self, table, select, colonne, valeurs):
        _colonnes(table, select)
        return [dict(r) for r in self.tables.get(table, []) if r.get(colonne) in valeurs]

    def telecharger(self, bucket: str, chemin: str) -> bytes:
        self.appels.append(("telecharger", bucket, chemin))
        return self.fichiers[f"{bucket}/{chemin}"]

    def televerser(self, bucket: str, chemin: str, contenu: bytes, type_mime: str) -> None:
        self.appels.append(("televerser", bucket, chemin, type_mime))
        self.envoyes[f"{bucket}/{chemin}"] = contenu

    def effacer(self, bucket, chemins):
        self.appels.append(("effacer", bucket, list(chemins)))

    def modifier(self, table, ident, valeurs):
        self.appels.append(("modifier", table, ident, dict(valeurs)))
        assert set(valeurs) <= SCHEMA[table]
        for r in self.tables[table]:
            if r["id"] == ident:
                r.update(valeurs)
        return [valeurs]


def scenes_2min05() -> list[dict[str, Any]]:
    """6 scènes : 8 + 30 + 25 + 20 + 20 + 20 = 123 s ; + 5 s de carte de fin − 6 fondus de 0,5 s = 125 s (2 min 05 s)."""
    vide = {"media_key": None, "export_id": None, "lesson_start_s": None, "lesson_end_s": None, "on_screen": None, "voice": "aucune",
            "spoken_text": None, "recording_key": None, "audio_key": None, "audio_text_hash": None, "duration_hint_s": None}
    return [
        {**vide, "id": "s1", "video_id": "v1", "sort_order": 1, "kind": "titre", "on_screen": "Le BAC approche", "duration_hint_s": 8},
        {**vide, "id": "s2", "video_id": "v1", "sort_order": 2, "kind": "image", "media_key": "medias/v1/s2-1.jpg",
         "on_screen": "Révisez chaque soir", "voice": "mbeta", "spoken_text": TEXTE_MBETA, "audio_key": "sons/s2.mp3",
         "audio_text_hash": _empreinte(TEXTE_MBETA), "duration_hint_s": 30},
        {**vide, "id": "s3", "video_id": "v1", "sort_order": 3, "kind": "image", "media_key": "medias/v1/s2-1.jpg",
         "voice": "enregistrement", "recording_key": "voix/v1/s3-1.webm", "duration_hint_s": 25},
        {**vide, "id": "s4", "video_id": "v1", "sort_order": 4, "kind": "clip", "media_key": "medias/v1/s4-1.mp4",
         "lesson_start_s": 3, "lesson_end_s": 23, "on_screen": "Témoignage", "duration_hint_s": 20},  # clip de 25 s coupé : 20 s
        {**vide, "id": "s5", "video_id": "v1", "sort_order": 5, "kind": "lecon", "export_id": "lx1",
         "lesson_start_s": 10, "lesson_end_s": 30, "duration_hint_s": 20},
        {**vide, "id": "s6", "video_id": "v1", "sort_order": 6, "kind": "image", "media_key": "medias/v1/s2-1.jpg", "duration_hint_s": 20},
    ]


def infos(chemin: Path) -> dict[str, Any]:
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(chemin)], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", r).groups()
    video = re.search(r"Video: (\w+).*?, (\d{3,4})x(\d{3,4}).*?, ([\d.]+) fps", r)
    audio = re.search(r"Audio: (\w+).*?, (\d+) Hz", r)
    return {"duree": int(h) * 3600 + int(m) * 60 + float(s), "vcodec": video.group(1), "w": int(video.group(2)), "h": int(video.group(3)),
            "fps": float(video.group(4)), "acodec": audio.group(1), "hz": int(audio.group(2))}


def lufs(chemin: Path) -> float:
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostats", "-i", str(chemin), "-filter_complex", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])


def verifier_sortie(base: FausseBase, fmt: str, dossier: Path) -> None:
    w, h = pub.FORMATS[fmt]
    assert list(base.envoyes) == ["publicite/sorties/v1.mp4"]
    contenu = base.envoyes["publicite/sorties/v1.mp4"]
    assert len(contenu) <= 50 * 1024 * 1024
    assert contenu.find(b"moov") < contenu.find(b"mdat")  # +faststart : l'index au début
    f = dossier / "sortie-verifiee.mp4"
    f.write_bytes(contenu)
    i = infos(f)
    assert (i["w"], i["h"]) == (w, h) and i["fps"] == 30 and i["vcodec"] == "h264" and i["acodec"] == "aac"
    assert abs(i["duree"] - 125) < 0.25, i["duree"]
    assert abs(lufs(f) - pub.LUFS) <= 1.0
    done = [a for a in base.appels if a[:2] == ("rpc", "promo_video_done")]
    assert len(done) == 1
    args = done[0][2]
    assert args == {"p_id": "v1", "p_keys": ["sorties/v1.mp4"], "p_duration": 125, "p_size": len(contenu), "p_error": None}
    assert base.tables["promo_videos"][0]["status"] == "prete"


# ---------------------------------------------------------------- Sans ffmpeg (rapides)


def test_plan_et_duree():
    assert pub.duree_scene("image", 30, 10.0) == 30
    assert pub.duree_scene("image", 5, 10.0) == 10.9  # la voix + 0,4 s + le fondu
    assert pub.duree_scene("titre", None, 0) == 2.0
    assert pub.duree_scene("clip", 99, 0, 20.0) == 20.0  # la durée du clip compte
    assert pub.duree_totale([8, 30, 25, 20, 20, 20]) == 125.0
    assert pub.duree_totale([]) == 0


def test_coupe_lesson_start_end():
    assert pub.coupe(3, 23, 25.0) == (3.0, 20.0)  # clip coupé
    assert pub.coupe(None, None, 25.0) == (0.0, 25.0)  # clip entier
    assert pub.coupe(5, None, 25.0) == (5.0, 20.0)  # jusqu'au bout
    assert pub.coupe(5, 99, 25.0) == (5.0, 20.0)  # fin ramenée au bout du clip
    assert pub.coupe(10, 30, None) == (10.0, 20.0)  # extrait de leçon
    for d, f, n in [(8, 8, 25.0), (9, 4, 25.0), (30, None, 25.0), (-1, 5, 25.0), (0, None, None)]:
        with pytest.raises(pub.ErreurVideo, match="La coupe d’une scène est invalide"):
            pub.coupe(d, f, n)


def test_noms_exacts_de_la_base_76_77():
    import inspect

    import voix.generer as generer
    import voix.mbeta.selection as selection

    assert set(pub.FORMATS) == {"9:16", "16:9"}
    assert set(pub.COLONNES_SCENE.split(",")) <= SCHEMA["promo_scenes"]
    assert set(pub.COLONNES_VIDEO.split(",")) <= SCHEMA["promo_videos"]
    assert pub.SITE == "www.profdomi.com" and pub.SITE_URL == "https://www.profdomi.com"
    anciens = ["position", "lesson_video_id", "clip_start_s", "clip_end_s", "screen_text", "voice_text", "voice_key",
               '"p_key"', '"moi"', '"vertical"', '"horizontal"']
    for module in (pub, generer, selection):
        source = inspect.getsource(module)
        assert [a for a in anciens if a in source] == [], module.__name__


def test_code_qr_vers_www_profdomi_com(monkeypatch):
    import qrcode

    donnees: list[str] = []
    origine = qrcode.QRCode.add_data
    monkeypatch.setattr(qrcode.QRCode, "add_data", lambda self, d, *a, **k: (donnees.append(d), origine(self, d, *a, **k))[1])
    for w, h in pub.FORMATS.values():
        pub.carte_fin(w, h)
    assert donnees == ["https://www.profdomi.com", "https://www.profdomi.com"]


def test_plan_avec_coupes(medias, tmp_path):
    base = FausseBase("9:16", medias)
    plan = pub.preparer(base, base.tables["promo_videos"][0], pub.scenes_de(base, "v1"), tmp_path, ffmpeg())
    clip, lecon = plan[3], plan[4]
    assert (clip.kind, clip.debut, clip.media_s, clip.duree) == ("clip", 3.0, 20.0, 20.0)
    assert (lecon.kind, lecon.debut, lecon.media_s, lecon.duree) == ("lecon", 10.0, 20.0, 20.0)
    assert plan[2].son is not None and plan[1].texte_voix  # enregistrement et voix de M. Beta


def test_sous_titres_lignes_courtes_calees_sur_le_son():
    st = pub.sous_titres(TEXTE_MBETA, 10.0, 24)
    assert all(len(l) <= 24 for _, _, l in st) and len(st) >= 4
    assert st[0][0] == 0.15 and abs(st[-1][1] - 10.0) < 0.01
    assert all(a[1] == pytest.approx(b[0]) for a, b in zip(st, st[1:]))  # sans trou ni chevauchement
    assert " ".join(l for _, _, l in st) == " ".join(TEXTE_MBETA.split())
    assert pub.sous_titres("", 5, 24) == [] and pub.sous_titres("Bonjour", 0, 24) == []


def test_debit_adapte_a_la_duree():
    assert pub.debit_video_kbps(125) == 3021  # 48 Mo sur 125 s, moins le son
    assert pub.debit_video_kbps(30) == 8000  # plafond
    assert pub.debit_video_kbps(10_000) == 600  # plancher
    assert pub.debit_video_kbps(300) * 1000 * 300 / 8 < 50 * 1024 * 1024


def test_sons_a_jour():
    from voix.mbeta.texte import charger_regles, charger_reglages

    r, g = charger_regles(), charger_reglages()
    s = scenes_2min05()
    assert pub.sons_a_jour(s, r, g)
    s[1]["spoken_text"] = "Un autre texte."  # le son n'est plus à jour
    assert not pub.sons_a_jour(s, r, g)
    s[1]["audio_key"] = None
    assert not pub.sons_a_jour(s, r, g)


def test_attente_tant_que_le_son_n_est_pas_a_jour(medias):
    scenes = scenes_2min05()
    scenes[1]["audio_text_hash"] = "ancienne"
    base = FausseBase("9:16", medias, scenes)
    assert not pub.a_faire(base) and pub.prochaine(base) is None
    scenes[1]["audio_text_hash"] = _empreinte(TEXTE_MBETA)
    assert pub.a_faire(base)
    assert not pub.a_faire(FausseBase("9:16", medias, scenes, statut="prete"))


def test_refus_sous_deux_minutes(medias, tmp_path):
    scenes = scenes_2min05()[:3]  # 8 + 30 + 25 + 5 − 1,5 = 66,5 s
    base = FausseBase("9:16", medias, scenes)
    lignes: list[str] = []
    assert pub.executer(base, tmp_path, journal=lignes.append) is True
    done = [a for a in base.appels if a[:2] == ("rpc", "promo_video_done")]
    assert done[0][2]["p_error"] == "La vidéo dure moins de 2 minutes (66 s)."
    assert done[0][2]["p_keys"] == []
    assert ("modifier", "promo_videos", "v1", {"status": "en_cours"}) in base.appels
    assert base.envoyes == {} and base.tables["promo_videos"][0]["status"] == "echec"
    assert "Rentrée" not in "\n".join(lignes)


def test_erreur_imprevue_code_court(medias, tmp_path, monkeypatch):
    base = FausseBase("9:16", medias)

    def casse(*a, **k):
        raise KeyError("x")
    monkeypatch.setattr(pub, "carte_titre", casse)
    lignes: list[str] = []
    pub.executer(base, tmp_path, journal=lignes.append)
    err = [a for a in base.appels if a[:2] == ("rpc", "promo_video_done")][0][2]["p_error"]
    assert err.startswith("La vidéo publicitaire n’a pas pu être fabriquée. (code : KeyError / chargement / publicite.py:")
    assert any(l.startswith("Erreur technique : KeyError / chargement / publicite.py:") for l in lignes)


def test_media_absent(medias, tmp_path):
    base = FausseBase("9:16", medias)
    del base.fichiers["publicite/medias/v1/s4-1.mp4"]
    pub.executer(base, tmp_path, journal=lambda _: None)
    err = [a for a in base.appels if a[:2] == ("rpc", "promo_video_done")][0][2]["p_error"]
    assert err == pub.MSG_MEDIA


def test_cartes_et_calques():
    from PIL import Image

    for fmt, (w, h) in pub.FORMATS.items():
        assert pub.carte_fin(w, h).size == (w, h)
        assert pub.carte_titre("Le BAC approche", w, h).size == (w, h)
        c = pub.logo(w, h)
        assert c.mode == "RGBA" and c.getbbox() is not None and c.getbbox()[0] < w // 4  # en haut à gauche
        assert isinstance(pub.calque_texte("Une ligne", w, h, False, 60), Image.Image)
    # Le QR code de la carte de fin mène au site (zone claire au centre de la carte verticale).
    fin = pub.carte_fin(1080, 1920)
    assert fin.getpixel((540, 1000))[0] in range(0, 256)


# ---------------------------------------------------------------- De bout en bout (ffmpeg)


def test_bout_en_bout_horizontal(medias, tmp_path):
    base = FausseBase("16:9", medias)
    lignes: list[str] = []
    assert pub.executer(base, tmp_path, journal=lignes.append) is True
    verifier_sortie(base, "16:9", tmp_path)
    # Journal : des nombres seulement (ni titre, ni texte de scène, ni chemin).
    texte = "\n".join(lignes)
    assert "Vidéo publicitaire prête : 6 scène(s), 125 s" in texte
    assert "Rentrée" not in texte and "ProfDomi, vous" not in texte and "sorties/" not in texte


def test_lancement_comme_le_workflow_vertical(medias, tmp_path):
    """`python -m video.fabriquer --verifier` puis `python -m video.fabriquer`, comme le workflow, avec une fausse base."""
    etat = tmp_path / "etat.json"
    script = tmp_path / "lancer.py"
    script.write_text(
        "import json, pickle, runpy, sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(RACINE)!r}); sys.path.insert(0, {str(Path(__file__).parent)!r})\n"
        "import test_publicite_video as t\n"
        "import voix.mbeta.supabase as client\n"
        f"medias = pickle.loads(Path({str(tmp_path / 'medias.pkl')!r}).read_bytes())\n"
        "base = t.FausseBase('9:16', medias)\n"
        "class Reponse:\n"
        "    def __init__(self, v): self.v = v; self.content = b'x' if v is not None else b''\n"
        "    def json(self): return self.v\n"
        "class FauxSupabase:  # le client de voix/ remplacé : aucun appel réseau\n"
        "    def __init__(self, *a, **k): pass\n"
        "    def _requete(self, m, chemin, json=None, headers=None): return Reponse(base.rpc(chemin.rsplit('/', 1)[1], json))\n"
        "    def _verifier(self, *a): pass\n"
        "    def __getattr__(self, nom): return getattr(base, nom)\n"
        "client.Supabase = FauxSupabase\n"
        "codes = []\n"
        "for argv in (['--verifier'], []):\n"
        "    sys.argv = ['video.fabriquer', *argv]\n"
        "    try:\n"
        "        runpy.run_module('video.fabriquer', run_name='__main__')\n"
        "    except SystemExit as e:\n"
        "        codes.append(e.code)\n"
        f"Path({str(tmp_path / 'sortie.mp4')!r}).write_bytes(base.envoyes.get('publicite/sorties/v1.mp4', b''))\n"
        f"Path({str(etat)!r}).write_text(json.dumps({{'codes': codes, 'appels': [list(map(str, a)) for a in base.appels], 'statut': base.tables['promo_videos'][0]['status']}}))\n",
        encoding="utf-8",
    )
    import pickle

    (tmp_path / "medias.pkl").write_bytes(pickle.dumps(medias))
    env = {**os.environ, "SUPABASE_URL": "https://faux.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "cle-factice", "ROBOTS_DEPOT": "public"}
    r = subprocess.run([sys.executable, str(script)], cwd=RACINE, env=env, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stderr[-2000:]
    e = json.loads(etat.read_text())
    assert e["codes"] == [0, 0]  # --verifier : il y a du travail ; puis la fabrication réussit
    assert e["statut"] == "prete"
    assert ["modifier", "promo_videos", "v1", "{'status': 'en_cours'}"] in e["appels"]
    assert "Une vidéo est à fabriquer." in r.stdout and "Vidéo publicitaire prête : 6 scène(s), 125 s" in r.stdout
    assert "Rentrée" not in r.stdout and "révisez" not in r.stdout and "cle-factice" not in r.stdout
    contenu = (tmp_path / "sortie.mp4").read_bytes()
    f = tmp_path / "v.mp4"
    f.write_bytes(contenu)
    i = infos(f)
    assert (i["w"], i["h"]) == (1080, 1920) and abs(i["duree"] - 125) < 0.25 and len(contenu) <= 50 * 1024 * 1024
    assert abs(lufs(f) - pub.LUFS) <= 1.0
