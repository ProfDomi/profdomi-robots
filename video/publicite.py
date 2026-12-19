"""Vidéos publicitaires ProfDomi (ordre n° 92, base n° 76) — fabriquées dans le workflow « Vidéos des leçons ».

Une ligne `promo_videos` `en_attente` est prise quand toutes ses scènes lues par M. Beta ont un son à jour
(publicite/sons/<scène>.mp3, empreinte égale à celle que calcule le robot des voix). Elle passe `en_cours`, la vidéo
est fabriquée, envoyée dans publicite/sorties/<vidéo>.mp4, puis promo_video_done est appelée (succès ou échec).

Qualité : 1080 × 1920 (9:16) ou 1920 × 1080 (16:9), 30 images/s ; images en zoom et déplacement lents ; clips et extraits
recadrés au format ; fondus de 0,5 s ; sous-titres incrustés (texte de M. Beta en lignes courtes, calés sur le son) ;
logo ProfDomi permanent ; carte de fin de 5 s (site + QR code) ; musique en boucle, baissée sous la voix, fondue au début
et à la fin ; son normalisé à −14 LUFS ; H.264 + AAC, +faststart, 50 Mo au plus (débit adapté à la durée).

Journaux : seulement des nombres et des codes (jamais un texte de scène, un titre, un nom ou un chemin).
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import time
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

from video.fabriquer import Base, ErreurVideo, code_erreur

BUCKET = "publicite"
BUCKET_EXPORTS = "exports"
FORMATS = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
FPS = 30
FONDU = 0.5
FIN_S = 5.0
MIN_S = 120
MAX_OCTETS = 50 * 1024 * 1024
CIBLE_OCTETS = 48 * 1024 * 1024  # marge : en-têtes et écart du débit
AUDIO_KBPS = 160
LUFS = -14.0
SITE = "__SITE__"  # remplacé par le vrai nom du site avant la mise en service
SITE_URL = f"https://{SITE}"
MINI_SCENE_S = 2.0
APRES_VOIX_S = 0.4  # silence après la voix, en plus du fondu

MSG_COURTE = "La vidéo dure moins de 2 minutes ({} s)."
MSG_GENERAL = "La vidéo publicitaire n’a pas pu être fabriquée."
MSG_SON = "Le son d’une scène lue par M. Beta est introuvable : la vidéo n’a pas pu être fabriquée."
MSG_MEDIA = "Un média d’une scène est introuvable : ajoutez-le de nouveau dans le Studio publicité."
MSG_LOURDE = "La vidéo dépasse 50 Mo même au débit le plus bas : raccourcissez-la."
MSG_VIDE = "La vidéo n’a aucune scène."
MSG_COUPE = "La coupe d’une scène est invalide : la fin doit venir après le début."

COLONNES_VIDEO = "id,title,format,status,music_key,music_volume,created_at"
COLONNES_SCENE = ("id,video_id,sort_order,kind,media_key,export_id,lesson_start_s,lesson_end_s,on_screen,voice,spoken_text,"
                  "recording_key,audio_key,audio_text_hash,duration_hint_s")


# ------------------------------------------------------------------ Choix de la vidéo à fabriquer


def _regles_voix():
    """Règles et réglages du robot des voix, et la voix de M. Beta (pour l'empreinte attendue des sons)."""
    from voix.mbeta.texte import charger_regles, charger_reglages

    return charger_regles(), charger_reglages()


def voix_mbeta(base: Base) -> str:
    """La voix de référence de M. Beta, choisie comme le fait le robot des voix (voix_de_secours)."""
    from voix.mbeta.selection import FICHIER_REFERENCE, professeurs, voix_de_secours

    try:
        lignes = base.lire("ai_professors", "id,name,subject_id,voice_reference_key,active")
    except Exception:  # noqa: BLE001
        return FICHIER_REFERENCE
    return voix_de_secours(professeurs(lignes))


def sons_a_jour(scenes: list[dict[str, Any]], regles, reglages) -> bool:
    """Toutes les scènes « M. Beta » ont-elles un son dont l'empreinte correspond au texte actuel ?"""
    from voix.mbeta.selection import empreinte_promo

    for s in scenes:
        if s.get("voice") != "mbeta":
            continue
        attendu = empreinte_promo(str(s.get("spoken_text") or ""), regles, reglages)
        if attendu is None:
            continue  # rien à dire : pas de son attendu
        if not s.get("audio_key") or s.get("audio_text_hash") != attendu:
            return False
    return True


def scenes_de(base: Base, video_id: str) -> list[dict[str, Any]]:
    lignes = base.lire("promo_scenes", COLONNES_SCENE, {"video_id": f"eq.{video_id}"})
    return sorted(lignes, key=lambda s: (float(s.get("sort_order") or 0), str(s.get("id"))))


def prochaine(base: Base) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """La plus ancienne vidéo `en_cours` (passage interrompu) ou `en_attente` dont les sons de M. Beta sont à jour."""
    from voix.mbeta.selection import reglages_du_professeur

    regles, reglages = _regles_voix()
    rp = None
    for statut in ("en_cours", "en_attente"):
        videos = base.lire("promo_videos", COLONNES_VIDEO, {"status": f"eq.{statut}", "order": "created_at.asc"})
        for v in sorted(videos, key=lambda x: str(x.get("created_at") or "")):
            scenes = scenes_de(base, str(v["id"]))
            if rp is None:
                rp = reglages_du_professeur(reglages, voix_mbeta(base))
            if sons_a_jour(scenes, regles, rp):
                return v, scenes
    return None


def a_faire(base: Base) -> bool:
    """Une vidéo publicitaire est-elle prête à fabriquer ? Tables absentes (base pas à jour) : non."""
    try:
        return prochaine(base) is not None
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ Plan et sous-titres (sans ffmpeg)


@dataclass
class PlanScene:
    kind: str
    duree: float
    voix_s: float = 0.0
    media: Path | None = None
    son: Path | None = None
    debut: float = 0.0  # clip ou extrait de leçon : début de la coupe (lesson_start_s)
    media_s: float | None = None  # clip ou extrait : longueur de la coupe (lesson_end_s − lesson_start_s)
    texte_ecran: str = ""
    texte_voix: str = ""  # sous-titres (M. Beta seulement)
    son_du_clip: bool = False


def duree_scene(kind: str, hint: float | None, voix_s: float, media_s: float | None = None) -> float:
    """Durée à l'écran d'une scène : celle du clip ou de l'extrait, ou la durée indiquée ; toujours assez pour la voix
    (plus le fondu) ; 2 secondes au moins."""
    base_s = media_s if kind in ("clip", "lecon") and media_s else (hint or 0.0)
    if voix_s > 0:
        base_s = max(base_s, voix_s + APRES_VOIX_S + FONDU)
    return round(max(MINI_SCENE_S, base_s), 3)


def coupe(debut: Any, fin: Any, longueur: float | None) -> tuple[float, float]:
    """Début et longueur d'une coupe (lesson_start_s, lesson_end_s) dans un média de `longueur` secondes.
    Sans début : 0 ; sans fin : jusqu'au bout du média ; une fin trop loin est ramenée au bout du média."""
    d = float(debut) if debut not in (None, "") else 0.0
    f = float(fin) if fin not in (None, "") else (longueur if longueur is not None else 0.0)
    if longueur is not None:
        f = min(f, longueur)
    if d < 0 or f - d <= 0:
        raise ErreurVideo(MSG_COUPE)
    return round(d, 3), round(f - d, 3)


def duree_totale(durees: list[float]) -> float:
    """Scènes + carte de fin, moins les fondus (un par passage d'une scène à la suivante, carte de fin comprise)."""
    if not durees:
        return 0.0
    return round(sum(durees) + FIN_S - FONDU * len(durees), 3)


def lignes_courtes(texte: str, maxi: int) -> list[str]:
    """Le texte en lignes de `maxi` caractères au plus, sans couper les mots ; coupe de préférence après la ponctuation."""
    mots = (texte or "").split()
    out: list[str] = []
    courante = ""
    for m in mots:
        essai = f"{courante} {m}".strip()
        if courante and (len(essai) > maxi or (re.search(r"[.!?;:]$", courante) and len(courante) >= maxi * 0.5)):
            out.append(courante)
            courante = m
        else:
            courante = essai
    if courante:
        out.append(courante)
    return out


def sous_titres(texte: str, voix_s: float, maxi: int, debut: float = 0.15) -> list[tuple[float, float, str]]:
    """(début, fin, ligne) : chaque ligne reste à l'écran au prorata de sa longueur, pendant la durée du son."""
    lignes = lignes_courtes(texte, maxi)
    if not lignes or voix_s <= 0:
        return []
    poids = [len(x) + 6 for x in lignes]  # +6 : petite pause entre deux lignes
    total = sum(poids)
    utile = max(0.5, voix_s - debut)
    out, t = [], debut
    for ligne, p in zip(lignes, poids):
        d = utile * p / total
        out.append((round(t, 3), round(t + d, 3), ligne))
        t += d
    return out


def debit_video_kbps(duree_s: float, cible: int = CIBLE_OCTETS) -> int:
    """Le débit vidéo pour rester sous 50 Mo : (cible − son) ÷ durée, entre 600 et 8 000 kbit/s."""
    if duree_s <= 0:
        return 8000
    total = cible * 8 / duree_s / 1000
    return int(max(600, min(8000, total - AUDIO_KBPS - 40)))


# ------------------------------------------------------------------ Images (Pillow)

NUIT = (20, 33, 61)
ORANGE = (242, 140, 40)
BLANC = (255, 255, 255)


def _police(taille: int, gras: bool = True):
    from video.images import police

    return police(taille, gras)


def couvrir(contenu: bytes, w: int, h: int):
    """L'image recadrée pour couvrir w × h (sans bandes), orientation EXIF respectée."""
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(BytesIO(contenu))).convert("RGB")
    return ImageOps.fit(img, (w, h), method=Image.Resampling.LANCZOS)


def carte_titre(texte: str, w: int, h: int):
    """« Titre seul » : le texte en grand, centré, sur le fond bleu nuit, avec un trait orange."""
    from PIL import Image, ImageDraw

    from video.images import ajuster

    img = Image.new("RGB", (w, h), NUIT)
    d = ImageDraw.Draw(img)
    zone_w, zone_h = int(w * 0.84), int(h * 0.5)
    f, lignes = ajuster(texte or "ProfDomi", zone_w, zone_h, maxi=int(min(w, h) * 0.11), mini=36, gras=True)
    pas = int(f.size * 1.3)
    y = (h - pas * len(lignes)) // 2
    for ligne in lignes:
        d.text(((w - f.getlength(ligne)) / 2, y), ligne, font=f, fill=BLANC)
        y += pas
    d.rounded_rectangle([w // 2 - 90, y + int(f.size * 0.35), w // 2 + 90, y + int(f.size * 0.35) + 12], radius=6, fill=ORANGE)
    return img


def calque_texte(texte: str, w: int, h: int, en_haut: bool, taille: int):
    """Un texte sur un bandeau arrondi semi-transparent (calque RGBA plein écran)."""
    from PIL import Image, ImageDraw

    from video.images import couper

    calque = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if not (texte or "").strip():
        return calque
    d = ImageDraw.Draw(calque)
    f = _police(taille)
    lignes = couper(texte, f, int(w * 0.82))[:3]
    pas = int(taille * 1.3)
    larg = max(f.getlength(x) for x in lignes)
    haut = pas * len(lignes)
    marge = int(taille * 0.5)
    x0 = (w - larg) / 2 - marge
    y0 = int(h * (0.12 if en_haut else 0.78)) - haut // 2
    d.rounded_rectangle([x0, y0 - marge // 2, x0 + larg + 2 * marge, y0 + haut + marge // 2], radius=int(taille * 0.4),
                        fill=(NUIT + (205,)) if en_haut else (0, 0, 0, 170))
    y = y0
    for ligne in lignes:
        d.text(((w - f.getlength(ligne)) / 2, y), ligne, font=f, fill=BLANC)
        y += pas
    return calque


def logo(w: int, h: int):
    """Le logo ProfDomi permanent, en haut à gauche (« Prof » blanc, « Domi » orange, petit fond)."""
    from PIL import Image, ImageDraw

    taille = int(min(w, h) * 0.045)
    f = _police(taille)
    calque = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(calque)
    x, y = int(min(w, h) * 0.04), int(min(w, h) * 0.035)
    lp, ld = f.getlength("Prof"), f.getlength("Domi")
    d.rounded_rectangle([x - 14, y - 6, x + lp + ld + 14, y + int(taille * 1.35)], radius=14, fill=(0, 0, 0, 110))
    d.text((x, y), "Prof", font=f, fill=BLANC)
    d.text((x + lp, y), "Domi", font=f, fill=ORANGE)
    return calque


def carte_fin(w: int, h: int, site: str = SITE, url: str = SITE_URL):
    """La carte de fin (5 s) : logo, « Révisez avec ProfDomi », le site et un QR code vers le site."""
    import qrcode
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (w, h), NUIT)
    d = ImageDraw.Draw(img)
    court = min(w, h)
    f1, f2 = _police(int(court * 0.11)), _police(int(court * 0.06))
    q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    q.add_data(url)
    q.make(fit=True)
    code = q.make_image(fill_color="black", back_color="white").get_image().convert("RGB")
    cote = int(court * (0.42 if h > w else 0.36))
    code = code.resize((cote, cote), Image.Resampling.NEAREST)
    lp = f1.getlength("Prof")
    lt = lp + f1.getlength("Domi")
    if h > w:  # vertical : logo, QR, site les uns sous les autres
        y = int(h * 0.22)
        d.text(((w - lt) / 2, y), "Prof", font=f1, fill=BLANC)
        d.text(((w - lt) / 2 + lp, y), "Domi", font=f1, fill=ORANGE)
        y += int(court * 0.2)
        accroche = "Révisez avec votre professeur virtuel"
        d.text(((w - f2.getlength(accroche)) / 2, y), accroche, font=f2, fill=BLANC)
        y += int(court * 0.14)
        img.paste(code, ((w - cote) // 2, y))
        y += cote + int(court * 0.06)
        d.text(((w - f1.getlength(site)) / 2, y), site, font=f1, fill=ORANGE)
    else:  # horizontal : texte à gauche, QR à droite
        x = int(w * 0.1)
        y = int(h * 0.26)
        d.text((x, y), "Prof", font=f1, fill=BLANC)
        d.text((x + lp, y), "Domi", font=f1, fill=ORANGE)
        y += int(court * 0.2)
        d.text((x, y), "Révisez avec votre professeur virtuel", font=f2, fill=BLANC)
        y += int(court * 0.14)
        d.text((x, y), site, font=f1, fill=ORANGE)
        img.paste(code, (int(w * 0.9) - cote, (h - cote) // 2))
    return img


def _png(img, chemin: Path) -> Path:
    img.save(chemin, "PNG", compress_level=1)
    return chemin


# ------------------------------------------------------------------ ffmpeg


def _ff(outil: str, args: list[str], message: str) -> subprocess.CompletedProcess:
    r = subprocess.run([outil, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode != 0:
        from video.montage import ErreurMontage

        raise ErreurMontage(message)
    return r


def duree_media(chemin: Path, outil: str) -> float:
    from video.montage import duree_audio

    return duree_audio(chemin, outil)


def a_du_son(chemin: Path, outil: str) -> bool:
    r = subprocess.run([outil, "-hide_banner", "-i", str(chemin)], capture_output=True, text=True)
    return "Audio:" in r.stderr


def _zoom(i: int, n: int, w: int, h: int, fort: bool = True) -> str:
    """Zoom lent (1 → 1,10, ou 1 → 1,04 pour un titre) avec un déplacement dans un sens qui change à chaque scène."""
    z = 0.10 if fort else 0.04
    sens = [("(iw-iw/zoom)*on/{n}", "(ih-ih/zoom)/2"), ("(iw-iw/zoom)*(1-on/{n})", "(ih-ih/zoom)/2"),
            ("(iw-iw/zoom)/2", "(ih-ih/zoom)*on/{n}"), ("(iw-iw/zoom)/2", "(ih-ih/zoom)*(1-on/{n})")][i % 4]
    x, y = (s.format(n=max(1, n)) for s in sens)
    return f"zoompan=z='1+{z}*on/{max(1, n)}':x='{x}':y='{y}':d=1:s={w}x{h}:fps={FPS}"


def segment(outil: str, i: int, p: PlanScene, w: int, h: int, dossier: Path, calques: list[tuple[Path, float | None, float | None]]) -> Path:
    """Une scène en mp4 (w × h, 30 i/s, AAC stéréo 48 kHz), exactement `p.duree` secondes, calques compris."""
    sortie = dossier / f"scene-{i:03d}.mp4"
    n = int(round(p.duree * FPS))
    args: list[str] = []
    if p.kind in ("image", "titre"):
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{p.duree:.3f}", "-i", str(p.media)]
        visuel = f"[0:v]scale={int(w * 1.25)}:{int(h * 1.25)},setsar=1,{_zoom(i, n, w, h, p.kind == 'image')}"
    else:  # clip ou extrait : recadré au format, dernière image tenue si la voix est plus longue
        if p.debut > 0:
            args += ["-ss", f"{p.debut:.3f}"]
        if p.media_s:
            args += ["-t", f"{p.media_s:.3f}"]  # la coupe s'arrête à lesson_end_s, même si la voix est plus longue
        args += ["-i", str(p.media)]
        visuel = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={FPS},"
                  f"tpad=stop_mode=clone:stop_duration={p.duree:.3f}")
    entrees = 1
    filtres = [f"{visuel},trim=duration={p.duree:.3f},setpts=PTS-STARTPTS,format=yuv420p[v0]"]
    courant = "v0"
    for k, (png, t0, t1) in enumerate(calques):
        args += ["-i", str(png)]
        quand = f":enable='between(t,{t0:.3f},{t1:.3f})'" if t0 is not None and t1 is not None else ""
        filtres.append(f"[{courant}][{entrees}:v]overlay=0:0:format=auto{quand}[v{k + 1}]")
        courant = f"v{k + 1}"
        entrees += 1
    # Son : la voix (si elle existe), le son du clip ou de l'extrait (baissé sous une voix), sinon du silence.
    sons: list[str] = []
    if p.son is not None:
        args += ["-i", str(p.son)]
        filtres.append(f"[{entrees}:a]aresample=48000,aformat=channel_layouts=stereo,adelay=150|150[voix]")
        sons.append("[voix]")
        entrees += 1
    if p.son_du_clip:
        vol = "0.25" if p.son is not None else "1.0"
        filtres.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol}[clip]")
        sons.append("[clip]")
    args += ["-f", "lavfi", "-t", f"{p.duree:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    sons.append(f"[{entrees}:a]")
    filtres.append(f"{''.join(sons)}amix=inputs={len(sons)}:duration=longest:normalize=0,apad,atrim=duration={p.duree:.3f}[a]")
    args += ["-filter_complex", ";".join(filtres), "-map", f"[{courant}]", "-map", "[a]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(FPS), "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", f"{p.duree:.3f}", str(sortie)]
    _ff(outil, args, "La fabrication d’une scène de la vidéo a échoué.")
    return sortie


def fin_segment(outil: str, png: Path, dossier: Path) -> Path:
    sortie = dossier / "fin.mp4"
    _ff(outil, ["-loop", "1", "-framerate", str(FPS), "-t", f"{FIN_S:.3f}", "-i", str(png),
                "-f", "lavfi", "-t", f"{FIN_S:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(FPS), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-t", f"{FIN_S:.3f}", str(sortie)], "La carte de fin a échoué.")
    return sortie


def enchainer(outil: str, morceaux: list[Path], durees: list[float], sortie: Path) -> None:
    """Fondus de 0,5 s entre les morceaux (image : xfade ; son : acrossfade)."""
    args: list[str] = []
    for m in morceaux:
        args += ["-i", str(m)]
    f: list[str] = []
    for k in range(len(morceaux)):
        f.append(f"[{k}:v]fps={FPS},format=yuv420p,setsar=1,settb=AVTB[v{k}in]")
    v, a = "v0in", "0:a"
    t = durees[0]
    for k in range(1, len(morceaux)):
        decalage = t - FONDU
        f.append(f"[{v}][v{k}in]xfade=transition=fade:duration={FONDU}:offset={decalage:.3f}[vx{k}]")
        f.append(f"[{a}][{k}:a]acrossfade=d={FONDU}:c1=tri:c2=tri[ax{k}]")
        v, a = f"vx{k}", f"ax{k}"
        t = t + durees[k] - FONDU
    args += ["-filter_complex", ";".join(f), "-map", f"[{v}]", "-map", f"[{a}]" if len(morceaux) > 1 else "0:a",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(sortie)]
    _ff(outil, args, "L’assemblage de la vidéo a échoué.")


def mesurer_lufs(outil: str, filtre: str, entrees: list[str]) -> dict[str, str]:
    """Premier passage de loudnorm : les mesures (JSON imprimé par ffmpeg), pour un second passage linéaire."""
    r = subprocess.run([outil, "-hide_banner", "-nostdin", *entrees, "-filter_complex",
                        f"{filtre},loudnorm=I={LUFS}:TP=-1.5:LRA=11:print_format=json[a]", "-map", "[a]", "-f", "null", "-"],
                       capture_output=True, text=True)
    trouve = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if r.returncode != 0 or not trouve:
        from video.montage import ErreurMontage

        raise ErreurMontage("La mesure du volume de la vidéo a échoué.")
    return json.loads(trouve.group(0))


def finaliser(outil: str, assemble: Path, musique: Path | None, volume: float, duree: float, sortie: Path, kbps: int) -> None:
    """Musique en boucle baissée sous la voix, fondue au début et à la fin ; −14 LUFS ; H.264 + AAC ; +faststart."""
    entrees = ["-i", str(assemble)]
    if musique is not None:
        entrees += ["-stream_loop", "-1", "-i", str(musique)]
        vol = max(0.0, min(1.0, float(volume)))
        fin_fondu = max(0.0, duree - 3.0)
        mix = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol:.3f},atrim=duration={duree:.3f},"
               f"afade=t=in:d=1.5,afade=t=out:st={fin_fondu:.3f}:d=3[m];[0:a]asplit=2[v1][v2];"
               f"[m][v1]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=450[md];"
               f"[v2][md]amix=inputs=2:duration=first:normalize=0")
    else:
        mix = "[0:a]anull"
    m = mesurer_lufs(outil, mix, entrees)
    norme = (f"loudnorm=I={LUFS}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
             f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    _ff(outil, [*entrees, "-filter_complex", f"{mix},{norme},aresample=48000[a]", "-map", "0:v", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.3)}k",
                "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p", "-r", str(FPS), "-profile:v", "high",
                "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ar", "48000", "-ac", "2",
                "-t", f"{duree:.3f}", "-movflags", "+faststart", str(sortie)], "L’encodage final de la vidéo a échoué.")


# ------------------------------------------------------------------ Fabrication


def _fichier(base: Base, bucket: str, cle: str, chemin: Path, message: str) -> Path:
    try:
        chemin.write_bytes(base.telecharger(bucket, cle))
    except Exception as e:  # noqa: BLE001
        raise ErreurVideo(message) from e
    return chemin


def _extrait(base: Base, outil: str, s: dict[str, Any], dossier: Path, i: int) -> Path:
    """La vidéo de la leçon (ses parties mises bout à bout) d'un extrait."""
    lignes = base.lire("lesson_video_exports", "id,status,storage_keys", {"id": f"eq.{s.get('export_id')}"})
    cles = [k for k in ((lignes[0].get("storage_keys") if lignes else None) or []) if k]
    if not cles:
        raise ErreurVideo(MSG_MEDIA)
    parts = [_fichier(base, BUCKET_EXPORTS, c, dossier / f"lecon-{i:03d}-{n}.mp4", MSG_MEDIA) for n, c in enumerate(cles)]
    if len(parts) == 1:
        return parts[0]
    liste = dossier / f"lecon-{i:03d}.txt"
    liste.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in parts), encoding="utf-8")
    sortie = dossier / f"lecon-{i:03d}.mp4"
    _ff(outil, ["-f", "concat", "-safe", "0", "-i", str(liste), "-c", "copy", str(sortie)], "La vidéo de la leçon est illisible.")
    return sortie


def preparer(base: Base, video: dict[str, Any], scenes: list[dict[str, Any]], dossier: Path, outil: str) -> list[PlanScene]:
    """Télécharge médias et sons, mesure les durées, et rend le plan des scènes (dans l'ordre)."""
    w, h = FORMATS.get(str(video.get("format")), FORMATS["9:16"])
    plan: list[PlanScene] = []
    for i, s in enumerate(scenes):
        kind = str(s.get("kind") or "titre")
        voix = str(s.get("voice") or "aucune")
        son: Path | None = None
        texte_voix = ""
        if voix == "mbeta" and str(s.get("spoken_text") or "").strip():
            son = _fichier(base, BUCKET, str(s.get("audio_key") or ""), dossier / f"voix-{i:03d}.mp3", MSG_SON) if s.get("audio_key") else None
            if son is None:
                raise ErreurVideo(MSG_SON)
            texte_voix = str(s.get("spoken_text") or "")
        elif voix == "enregistrement" and s.get("recording_key"):
            son = _fichier(base, BUCKET, str(s["recording_key"]), dossier / f"voix-{i:03d}.son", MSG_MEDIA)
        voix_s = duree_media(son, outil) if son else 0.0
        media: Path | None = None
        media_s: float | None = None
        debut = 0.0
        son_du_clip = False
        if kind == "image":
            if not s.get("media_key"):
                raise ErreurVideo(MSG_MEDIA)
            brut = _fichier(base, BUCKET, str(s["media_key"]), dossier / f"brut-{i:03d}", MSG_MEDIA)
            media = _png(couvrir(brut.read_bytes(), w, h), dossier / f"image-{i:03d}.png")
            brut.unlink(missing_ok=True)
        elif kind == "clip":
            if not s.get("media_key"):
                raise ErreurVideo(MSG_MEDIA)
            media = _fichier(base, BUCKET, str(s["media_key"]), dossier / f"clip-{i:03d}.mp4", MSG_MEDIA)
            debut, media_s = coupe(s.get("lesson_start_s"), s.get("lesson_end_s"), duree_media(media, outil))
            son_du_clip = a_du_son(media, outil)
        elif kind == "lecon":
            media = _extrait(base, outil, s, dossier, i)
            if s.get("lesson_end_s") in (None, ""):
                raise ErreurVideo(MSG_COUPE)
            debut, media_s = coupe(s.get("lesson_start_s"), s.get("lesson_end_s"), None)
            son_du_clip = a_du_son(media, outil)
        else:  # titre seul
            kind = "titre"
            media = _png(carte_titre(str(s.get("on_screen") or ""), w, h), dossier / f"titre-{i:03d}.png")
        hint = s.get("duration_hint_s")
        duree = duree_scene(kind, float(hint) if hint not in (None, "") else None, voix_s, media_s)
        plan.append(PlanScene(kind=kind, duree=duree, voix_s=voix_s, media=media, son=son, debut=debut, media_s=media_s,
                              texte_ecran="" if kind == "titre" else str(s.get("on_screen") or ""),
                              texte_voix=texte_voix, son_du_clip=son_du_clip))
    return plan


@dataclass
class Resultat:
    cle: str
    duree: int
    taille: int
    scenes: int
    etapes: dict[str, float] = field(default_factory=dict)


def fabriquer(base: Base, video: dict[str, Any], scenes: list[dict[str, Any]], dossier: Path, outil: str | None = None,
              journal: Callable[[str], None] = print) -> Resultat:
    """Fabrique la vidéo, l'envoie dans publicite/sorties/<id>.mp4 et appelle promo_video_done.
    En cas d'échec : promo_video_done avec p_error (message court, code comme l'ordre n° 88 bis) et ErreurVideo."""
    from video import montage

    ident = str(video["id"])
    etape = "chargement"
    try:
        if not scenes:
            raise ErreurVideo(MSG_VIDE)
        outil = outil or montage.ffmpeg()
        w, h = FORMATS.get(str(video.get("format")), FORMATS["9:16"])
        plan = preparer(base, video, scenes, dossier, outil)
        durees = [p.duree for p in plan]
        prevue = duree_totale(durees)
        if prevue < MIN_S:  # avant le long calcul : on sait déjà que ce sera trop court
            raise ErreurVideo(MSG_COURTE.format(int(math.floor(prevue))))
        musique = None
        if video.get("music_key"):
            etape = "son"
            musique = _fichier(base, BUCKET, str(video["music_key"]), dossier / "musique.son", MSG_MEDIA)
        etape = "image"
        logo_png = _png(logo(w, h), dossier / "logo.png")
        maxi = 24 if h > w else 42
        taille_st = int(min(w, h) * (0.058 if h > w else 0.05))
        morceaux: list[Path] = []
        for i, p in enumerate(plan):
            etape = "image"
            calques: list[tuple[Path, float | None, float | None]] = []
            if p.texte_ecran.strip():
                calques.append((_png(calque_texte(p.texte_ecran, w, h, True, int(min(w, h) * 0.055)), dossier / f"ecran-{i:03d}.png"), None, None))
            for k, (t0, t1, ligne) in enumerate(sous_titres(p.texte_voix, p.voix_s, maxi)):
                calques.append((_png(calque_texte(ligne, w, h, False, taille_st), dossier / f"st-{i:03d}-{k:03d}.png"), t0, t1))
            calques.append((logo_png, None, None))
            etape = "segment"
            morceaux.append(segment(outil, i, p, w, h, dossier, calques))
            for c, _, _ in calques:
                if c != logo_png:
                    c.unlink(missing_ok=True)
        etape = "image"
        fin_png = _png(carte_fin(w, h), dossier / "fin.png")
        etape = "segment"
        morceaux.append(fin_segment(outil, fin_png, dossier))
        etape = "assemblage"
        assemble = dossier / "assemble.mkv"
        enchainer(outil, morceaux, durees + [FIN_S], assemble)
        for m in morceaux:
            m.unlink(missing_ok=True)
        sortie = dossier / "sortie.mp4"
        kbps = debit_video_kbps(prevue)
        etape = "son"
        finaliser(outil, assemble, musique, float(video.get("music_volume") if video.get("music_volume") is not None else 0.3), prevue, sortie, kbps)
        while sortie.stat().st_size > MAX_OCTETS:
            if kbps <= 600:
                raise ErreurVideo(MSG_LOURDE)
            kbps = max(600, int(kbps * 0.8))
            finaliser(outil, assemble, musique, float(video.get("music_volume") or 0.3), prevue, sortie, kbps)
        reelle = duree_media(sortie, outil)
        if reelle < MIN_S:
            raise ErreurVideo(MSG_COURTE.format(int(math.floor(reelle))))
        etape = "envoi"
        contenu = sortie.read_bytes()
        cle = f"sorties/{ident}.mp4"
        base.televerser(BUCKET, cle, contenu, "video/mp4")
        duree = int(round(reelle))
        base.rpc("promo_video_done", {"p_id": ident, "p_keys": [cle], "p_duration": duree, "p_size": len(contenu), "p_error": None})
        journal(f"Vidéo publicitaire prête : {len(plan)} scène(s), {duree} s, {len(contenu) // 1024} Ko, {kbps} kbit/s.")
        return Resultat(cle=cle, duree=duree, taille=len(contenu), scenes=len(plan))
    except ErreurVideo as e:
        _echec(base, ident, str(e), journal)
        raise
    except Exception as e:  # noqa: BLE001 - imprévue : code court (ordre n° 88 bis), jamais la trace ni un texte
        from video.montage import ErreurMontage

        code = code_erreur(e, etape)
        journal(f"Erreur technique : {code}.")
        msg = (str(e) if isinstance(e, ErreurMontage) else MSG_GENERAL) + f" (code : {code})"
        _echec(base, ident, msg, journal)
        raise ErreurVideo(msg) from None


def _echec(base: Base, ident: str, message: str, journal: Callable[[str], None]) -> None:
    try:
        base.rpc("promo_video_done", {"p_id": ident, "p_keys": [], "p_duration": None, "p_size": None, "p_error": message})
    except Exception:  # noqa: BLE001
        journal("Impossible d’enregistrer l’échec de la vidéo publicitaire (nouvel essai au prochain passage).")
    journal("Vidéo publicitaire en échec.")


def executer(base: Base, dossier: Path, journal: Callable[[str], None] = print) -> bool:
    """Une vidéo publicitaire par passage : `en_cours`, fabrication, promo_video_done. Renvoie True si une vidéo a été prise."""
    try:
        trouve = prochaine(base)
    except Exception as e:  # noqa: BLE001 - tables absentes : rien
        journal(f"Vidéos publicitaires non lues ({type(e).__name__}).")
        return False
    if not trouve:
        return False
    video, scenes = trouve
    if video.get("status") != "en_cours":
        base.modifier("promo_videos", str(video["id"]), {"status": "en_cours"})
    debut = time.monotonic()
    try:
        fabriquer(base, video, scenes, dossier, journal=journal)
    except ErreurVideo:
        pass  # l'échec est enregistré : le workflow ne doit pas échouer
    journal(f"Durée de fabrication (publicité) : {time.monotonic() - debut:.0f} s.")
    return True
