"""Ordre n° 53 — la vidéo avec une image : elle occupe l'écran pendant sa description, centrée sans être déformée."""
import json
import subprocess
from io import BytesIO

from PIL import Image

from video import fabriquer as fab, images
from video.sequence import resume, sequence, texte_figure
from video.tests.test_video import FausseBase, JOB, _lecon


def _png(l: int, h: int, couleur=(0, 90, 170)) -> bytes:
    b = BytesIO()
    Image.new("RGB", (l, h), couleur).save(b, "PNG")
    return b.getvalue()


def test_image_centree_sans_deformation_legende_en_bas():
    im = images.figure(_png(400, 400), "Une cellule animale", "Schéma de l’enseignant")
    assert im.size == (1280, 720)
    # L'image carrée reste carrée : le bleu occupe la même largeur et la même hauteur, au centre.
    px = im.load()
    bleu = [(x, y) for x in range(0, 1280, 4) for y in range(0, 720, 4) if px[x, y] == (0, 90, 170)]
    xs, ys = [p[0] for p in bleu], [p[1] for p in bleu]
    larg, haut = max(xs) - min(xs), max(ys) - min(ys)
    assert abs(larg - haut) <= 8
    assert abs((max(xs) + min(xs)) / 2 - 640) <= 8
    assert max(ys) < 720 - 60  # la légende a sa place en bas
    # Image très large : toute la largeur utile, hauteur réduite d'autant.
    large = images.figure(_png(1600, 400), None)
    px = large.load()
    bleu = [x for x in range(0, 1280, 2) if px[x, 360] == (0, 90, 170)]
    assert max(bleu) - min(bleu) >= 1200


def test_ordre_et_texte_lu():
    entree = {"lesson": {"number": 1, "title": "La cellule"}, "sections": [{"id": "s", "parent_id": None, "code": "I", "title": "La cellule", "level": 1, "sort_order": 1}],
              "sentences": [{"id": "p1", "section_id": "s", "sort_order": 1, "text": "Voici une cellule."}, {"id": "p2", "section_id": "s", "sort_order": 2, "text": "Elle a un noyau."}],
              "figures": [{"id": "f", "section_id": "s", "sort_order": 1, "image_key": "v/c.webp", "caption": "Une cellule", "spoken_text": "Le schéma montre une cellule animale."}]}
    assert [(e["kind"], e["id"]) for e in resume(sequence(entree))][1:5] == [("section", "s"), ("sentence", "p1"), ("figure", "f"), ("sentence", "p2")]
    assert texte_figure({"spoken_text": "", "caption": "Une cellule"}) == "Une cellule"


def test_vraie_video_avec_une_image(tmp_path):
    t = _lecon()
    t["lesson_figures"] = [{"id": "f1", "section_id": "s-1", "sort_order": 1, "image_key": "v2/schema.webp", "width": 800, "height": 600,
                            "caption": "Le sujet et ses mots clés", "spoken_text": "Le schéma montre le sujet, mots clés entourés.", "source": None, "audio_key": None, "audio_text_hash": None}]
    webp = BytesIO()
    Image.new("RGB", (800, 600), (255, 200, 0)).save(webp, "WEBP")
    base = FausseBase(t, fichiers={"lecons-images/v2/schema.webp": webp.getvalue()}, prochain=[JOB])
    r = fab.fabriquer(base, JOB, tmp_path, journal=lambda _: None)
    assert ("telecharger", "lecons-images/v2/schema.webp") in base.appels
    fichier = tmp_path / "verif.mp4"
    fichier.write_bytes(base.envoyes["exports/u-charles/e-1-1.mp4"])
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(fichier)], capture_output=True, text=True, check=True).stdout)
    # Titre, partie, phrase, image (sans son : durée selon la description), fin.
    assert r["duree"] >= 15 and abs(float(info["format"]["duration"]) - r["duree"]) < 0.8


def test_image_absente_la_description_reste(tmp_path):
    t = _lecon()
    t["lesson_figures"] = [{"id": "f1", "section_id": "s-1", "sort_order": 1, "image_key": "v2/absente.webp", "caption": "Absente", "spoken_text": None, "audio_key": None, "audio_text_hash": None}]
    base = FausseBase(t, prochain=[JOB])
    r = fab.fabriquer(base, JOB, tmp_path, journal=lambda _: None)
    assert r["keys"] and [a for a in base.appels if a[0] == "video_export_done"][0][1]["p_error"] is None
