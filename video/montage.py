"""Assemblage ffmpeg : une image fixe par étape, son AAC mono, parties de 45 Mo au plus (ordre n° 41)."""
from __future__ import annotations

import math
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

PARTIE_MAX = 45 * 1024 * 1024  # 45 Mo : limite de 50 Mo par fichier du stockage gratuit
PAUSE_S = 5  # écran « À toi : fais l'exercice »
MINI_S = 3
PAR_MOT_S = 0.4
CRF = 35  # élevé : lisible, mais léger (images fixes)


class ErreurMontage(RuntimeError):
    """Une erreur courte, en français, sans trace technique."""


def ffmpeg() -> str:
    """ffmpeg du système (ubuntu-latest) ou celui fourni par le paquet pip imageio-ffmpeg."""
    trouve = shutil.which("ffmpeg")
    if trouve:
        return trouve
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:  # pragma: no cover - dépend de la machine
        raise ErreurMontage("L’outil de fabrication des vidéos est indisponible.") from e


def duree_sans_son(texte: str) -> float:
    """Sans son : 0,4 seconde par mot, au moins 3 secondes."""
    mots = len([m for m in (texte or "").split() if any(c.isalnum() for c in m)])
    return max(float(MINI_S), round(mots * PAR_MOT_S, 2))


def duree_audio(chemin: Path, outil: str | None = None) -> float:
    """Durée d'un son (lue par ffmpeg, sans ffprobe)."""
    r = subprocess.run([outil or ffmpeg(), "-hide_banner", "-i", str(chemin), "-f", "null", "-"], capture_output=True, text=True)
    trouve = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr) or re.findall(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not trouve:
        raise ErreurMontage("Un son de la leçon est illisible.")
    h, m, s = trouve[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def segment(image: Path, son: Path | None, duree: float, sortie: Path, outil: str | None = None, debut: float = 0.0) -> int:
    """Un morceau vidéo : l'image fixe pendant `duree` (arrondie à la seconde au-dessus), avec son ou silence.
    Ordre n° 98 : `debut` (secondes), la partie du son qui commence là (une page d'un texte d'étude lu).
    Renvoie la durée en secondes (entière : les morceaux s'enchaînent sans décalage)."""
    d = max(1, math.ceil(duree - 1e-6))
    cmd = [outil or ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", "1", "-t", str(d), "-i", str(image)]
    if son is not None:
        cmd += (["-ss", f"{debut:.3f}"] if debut > 0 else []) + ["-i", str(son), "-af", "apad"]
    else:
        cmd += ["-f", "lavfi", "-t", str(d), "-i", "anullsrc=r=24000:cl=mono"]
    cmd += ["-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", str(CRF),
            "-pix_fmt", "yuv420p", "-r", "1", "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-ar", "24000", "-t", str(d), str(sortie)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not sortie.exists():
        raise ErreurMontage("La fabrication d’une image de la vidéo a échoué.")
    return d


def assembler(morceaux: list[Path], sortie: Path, outil: str | None = None) -> None:
    """Met les morceaux bout à bout (sans réencoder)."""
    liste = sortie.with_suffix(".txt")
    liste.write_text("".join(f"file '{m.resolve().as_posix()}'\n" for m in morceaux), encoding="utf-8")
    r = subprocess.run([outil or ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(liste),
                        "-c", "copy", "-movflags", "+faststart", str(sortie)], capture_output=True, text=True)
    liste.unlink(missing_ok=True)
    if r.returncode != 0 or not sortie.exists():
        raise ErreurMontage("L’assemblage de la vidéo a échoué.")


@dataclass
class Morceau:
    """Une étape fabriquée : son fichier, sa taille, et si elle commence une partie de la leçon (titre de partie)."""

    chemin: Path
    taille: int
    debut_section: bool


def parties(morceaux: list[Morceau], maxi: int = PARTIE_MAX) -> list[list[Morceau]]:
    """Découpe en parties de `maxi` octets au plus, entre deux sections (jamais au milieu d'une phrase).
    Une section plus grosse que la limite est coupée entre deux étapes."""
    blocs: list[list[Morceau]] = []
    for m in morceaux:
        if m.debut_section or not blocs:
            blocs.append([m])
        else:
            blocs[-1].append(m)
    out: list[list[Morceau]] = []
    courante: list[Morceau] = []
    taille = 0
    marge = 64 * 1024  # en-têtes du fichier assemblé
    for bloc in blocs:
        t = sum(m.taille for m in bloc)
        if courante and taille + t + marge > maxi:
            out.append(courante)
            courante, taille = [], 0
        if t + marge > maxi:  # section énorme : coupée entre deux étapes
            for m in bloc:
                if courante and taille + m.taille + marge > maxi:
                    out.append(courante)
                    courante, taille = [], 0
                courante.append(m)
                taille += m.taille
            continue
        courante.extend(bloc)
        taille += t
    if courante:
        out.append(courante)
    return out
