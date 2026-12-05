"""Ordre n° 48 — les formules dans la vidéo : rendues en image par matplotlib mathtext (fond transparent, blanc craie).

Une formule que mathtext ne sait pas dessiner (système, environnement, commande inconnue) est remplacée par son
texte dit (la même conversion que la voix). matplotlib n'est chargé qu'au premier dessin de formule.
"""
from __future__ import annotations

import re
from functools import lru_cache
from io import BytesIO

from PIL import Image

from voix.mbeta.parle import Formule, decouper, parler_formule

# mhchem (\ce{…}) → mathtext : indices, charges et flèches.
_ESPECE = re.compile(r"([A-Z][a-z]?|\))([0-9]+)")


def _chimie(contenu: str) -> str:
    morceaux = []
    for part in contenu.split():
        if part in ("->", "→", "="):
            morceaux.append(r"\rightarrow")
        elif part in ("<=>", "<->", "⇌"):
            morceaux.append(r"\rightleftharpoons")
        elif part == "+":
            morceaux.append("+")
        else:
            p = re.sub(r"\((aq|s|l|g)\)", r"_{(\1)}", part)
            p = re.sub(r"\^\{?([0-9]*[+-])\}?", r"^{\1}", p)
            p = _ESPECE.sub(r"\1_{\2}", p)
            p = re.sub(r"([A-Z][a-z]?)", r"\\mathrm{\1}", p)
            morceaux.append(p)
    return " ".join(morceaux)


def vers_mathtext(tex: str) -> str:
    """Quelques écritures de KaTeX en écritures de mathtext."""
    t = tex.strip()
    m = re.fullmatch(r"\\ce\s*\{(.*)\}", t, re.S)
    if m:
        return _chimie(m.group(1))
    t = re.sub(r"\\(?:text|textrm|operatorname)\s*\{", r"\\mathrm{", t)
    t = t.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac").replace(r"\leqslant", r"\leq").replace(r"\geqslant", r"\geq")
    t = t.replace("{,}", ",")
    return t


@lru_cache(maxsize=512)
def _dessin(tex: str, taille: int, couleur: tuple[int, int, int]) -> bytes | None:
    """PNG transparent de la formule, ou None si mathtext ne sait pas la dessiner."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib.figure import Figure

        sortie = BytesIO()
        fig = Figure(figsize=(0.01, 0.01))
        fig.patch.set_alpha(0)
        # À 100 points par pouce, une taille de `taille` × 0,6 points ≈ la hauteur des lettres de la police Kalam.
        fig.text(0, 0, f"${vers_mathtext(tex)}$", fontsize=taille * 0.6, color="#%02x%02x%02x" % couleur)
        fig.savefig(sortie, dpi=100, format="png", transparent=True, bbox_inches="tight", pad_inches=0.04)
        return sortie.getvalue()
    except Exception:  # noqa: BLE001 - écriture inconnue : on dira la formule
        return None


def image_formule(tex: str, taille: int, couleur: tuple[int, int, int]) -> Image.Image | None:
    """La formule en image RGBA rognée (None : non prise en charge, utiliser le texte dit)."""
    png = _dessin(tex, taille, couleur)
    if not png:
        return None
    im = Image.open(BytesIO(png)).convert("RGBA")
    boite = im.getbbox()
    return im.crop(boite) if boite else None


def a_formule(texte: str) -> bool:
    return any(isinstance(p, Formule) for p in decouper(texte or ""))


def morceaux(texte: str) -> list[str | Formule]:
    return decouper(texte or "")


def repli(tex: str) -> str:
    """Le texte dit d'une formule (quand mathtext ne la dessine pas)."""
    return parler_formule(tex)
