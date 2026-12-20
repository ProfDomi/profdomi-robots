"""Ordre n° 98 (base n° 79) — un texte d'étude dans la vidéo d'une leçon.

Le texte est montré en pages lisibles (police à empattements, comme le cadre du site), avec ses numéros de ligne
dans la marge (toutes les 5 lignes, mêmes numéros que le site) et ses références en italique en bas de page.

- Avec la lecture du professeur : les pages défilent au rythme du son (chaque page reçoit une part du son
  proportionnelle à ce qu'elle contient à dire, plus les pauses de 0,6 s entre ses paragraphes).
- Sans lecture : une pause d'environ 15 s par bloc de 10 lignes (comme le temps de lecture du site).

Aucun texte n'est écrit dans les journaux : seulement des nombres.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from video import images
from voix.mbeta.textes_etude import PAUSE_PARAGRAPHES_MS, lignes, numero_affiche, secondes_de_lecture

LARGEUR, HAUTEUR = images.LARGEUR, images.HAUTEUR
PAPIER = (252, 250, 244)
ENCRE = (28, 32, 40)
GRIS = (120, 126, 138)
TAILLE = 30
INTERLIGNE = 1.45
# Zone du texte (sous le bandeau) : marges, gouttière des numéros de ligne, titre et pied de page.
CADRE = (24, 84, LARGEUR - 24, HAUTEUR - 24)
GOUTTIERE = 84
MARGE = 40
HAUT_TITRE = 52
HAUT_PIED = 44
LISEZ_SEUL = "Lis le texte à ton rythme."


def _police_serif(style: str, taille: int) -> ImageFont.FreeTypeFont:
    """DejaVu Serif (livrée avec matplotlib, déjà installé pour les formules) ; sinon la police du tableau."""
    noms = {"": "DejaVuSerif.ttf", "gras": "DejaVuSerif-Bold.ttf", "italique": "DejaVuSerif-Italic.ttf"}
    try:
        import matplotlib

        return ImageFont.truetype(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", noms[style]), taille)
    except Exception:  # noqa: BLE001
        return images.police(taille, style == "gras")


@dataclass
class Rang:
    """Une ligne à l'écran : le morceau de texte, le numéro de la ligne du texte et s'il est écrit dans la marge."""

    texte: str
    n: int | None  # numéro de la ligne du texte (None : ligne vide entre deux paragraphes)
    premier: bool = True  # premier rang de cette ligne (le numéro n'est écrit que là)
    paragraphe: bool = False  # premier rang d'un nouveau paragraphe (après une ligne vide) : pause de 0,6 s avant

    @property
    def vide(self) -> bool:
        return self.n is None


@dataclass
class Page:
    rangs: list[Rang]
    caracteres: int = 0  # ce qu'il y a à dire sur la page
    paragraphes: int = 0  # changements de paragraphe sur la page (pauses de 0,6 s)
    lignes: int = 0  # lignes numérotées commencées sur la page
    debut: float = 0.0  # dans le son du texte (secondes)
    duree: int = 0  # durée de la page dans la vidéo (secondes entières)
    numeros: list[int] = field(default_factory=list)


def _couper(texte: str, f: ImageFont.FreeTypeFont, largeur: int) -> list[str]:
    """Passe à la ligne entre deux mots (un mot trop long reste seul)."""
    out, courante = [], ""
    for mot in texte.split():
        essai = f"{courante} {mot}".strip()
        if f.getlength(essai) <= largeur or not courante:
            courante = essai
        else:
            out.append(courante)
            courante = mot
    return out + [courante] if courante else out or [""]


def zone_texte() -> tuple[int, int]:
    """(largeur, nombre de rangs) de la zone du texte."""
    largeur = CADRE[2] - CADRE[0] - GOUTTIERE - 2 * MARGE
    hauteur = CADRE[3] - CADRE[1] - HAUT_TITRE - HAUT_PIED - 2 * 16
    return largeur, max(4, int(hauteur // (TAILLE * INTERLIGNE)))


def paginer(texte: str) -> list[Page]:
    """Les pages du texte : lignes coupées à la largeur, jamais de ligne vide en haut d'une page."""
    f = _police_serif("", TAILLE)
    largeur, par_page = zone_texte()
    rangs: list[Rang] = []
    apres_vide = False
    for n, l in lignes(texte):
        if n is None:
            rangs.append(Rang("", None))
            apres_vide = True
            continue
        rangs += [Rang(m, n, i == 0, apres_vide and i == 0) for i, m in enumerate(_couper(l, f, largeur))]
        apres_vide = False
    pages: list[Page] = []
    courante: list[Rang] = []
    for r in rangs:
        if r.vide:
            if not courante:
                continue  # pas de ligne vide en haut d'une page
        if len(courante) >= par_page:
            pages.append(Page(courante))
            courante = []
            if r.vide:
                continue
        courante.append(r)
    if courante:
        pages.append(Page(courante))
    # Ce que contient chaque page : caractères à dire, paragraphes commencés, lignes numérotées commencées.
    for p in pages:
        for r in p.rangs:
            if r.vide:
                continue
            p.caracteres += len(r.texte)
            p.paragraphes += int(r.paragraphe)
            if r.premier:
                p.lignes += 1
                p.numeros.append(int(r.n or 0))
    return pages or [Page([Rang("", None)])]


def minuter(pages: list[Page], duree_son: float | None, nb_lignes: int) -> list[Page]:
    """Durée de chaque page (secondes entières) et, avec le son, le début de sa part du son.

    Avec le son : une part du temps de parole proportionnelle aux caractères de la page, plus 0,6 s par paragraphe
    commencé sur la page ; les bornes sont arrondies à la seconde (les morceaux vidéo durent des secondes entières),
    le son est coupé aux mêmes bornes : image et voix restent ensemble.
    Sans son : environ 15 s par bloc de 10 lignes, réparties selon les lignes de chaque page (5 s au moins)."""
    if duree_son is None:
        total = secondes_de_lecture(nb_lignes)
        lignes_total = sum(p.lignes for p in pages) or 1
        for p in pages:
            p.duree = max(5, round(total * p.lignes / lignes_total)) if len(pages) > 1 else total
        return pages
    pause = PAUSE_PARAGRAPHES_MS / 1000
    pauses = sum(p.paragraphes for p in pages) * pause
    parole = max(0.0, duree_son - pauses)
    car_total = sum(p.caracteres for p in pages) or 1
    fin_totale = max(1, math.ceil(duree_son - 1e-6))
    cumul, borne = 0.0, 0
    for i, p in enumerate(pages):
        cumul += parole * p.caracteres / car_total + p.paragraphes * pause
        reste = len(pages) - i - 1
        fin = fin_totale if not reste else min(max(borne + 1, round(cumul)), fin_totale - reste)
        fin = max(fin, borne + 1)
        p.debut, p.duree = float(borne), fin - borne
        borne = fin
    return pages


def references(t: dict[str, Any]) -> str:
    """« Auteur, Œuvre, date » (comme referenceLine du site)."""
    return ", ".join(x for x in (str(t.get(k) or "").strip() for k in ("author", "work", "text_date")) if x)


def image_page(t: dict[str, Any], page: Page, k: int, n: int, bandeau: str, avec_son: bool) -> Image.Image:
    """Une page du texte : bandeau, feuille claire, titre, lignes (numéros dans la marge), références en italique."""
    im = Image.new("RGB", (LARGEUR, HAUTEUR), images.NUIT)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, LARGEUR, 64), fill=images.BANDEAU)
    d.text((32, 32), bandeau, font=images.police(28, True), fill=images.ORANGE, anchor="lm")
    d.rounded_rectangle(CADRE, radius=14, fill=PAPIER)
    x_txt = CADRE[0] + MARGE + GOUTTIERE
    y = CADRE[1] + 16
    titre = str(t.get("title") or "").strip()
    if titre:
        f_titre = _police_serif("gras", 28)
        d.text((x_txt, y + HAUT_TITRE // 2), _couper(titre, f_titre, CADRE[2] - x_txt - MARGE)[0], font=f_titre, fill=ENCRE, anchor="lm")
    y += HAUT_TITRE
    f, f_num = _police_serif("", TAILLE), _police_serif("", int(TAILLE * 0.72))
    pas = int(TAILLE * INTERLIGNE)
    numeroter = t.get("line_numbers") is not False
    for r in page.rangs:
        if not r.vide:
            if numeroter and r.premier and numero_affiche(r.n):
                d.text((x_txt - 18, y + pas / 2), str(r.n), font=f_num, fill=GRIS, anchor="rm")
            d.text((x_txt, y + pas / 2), r.texte, font=f, fill=ENCRE, anchor="lm")
        y += pas
    # Pied de page : références en italique, la page, et sans son « Lis le texte à ton rythme. ».
    y_pied = CADRE[3] - 16 - HAUT_PIED // 2
    refs = references(t)
    gauche = refs if refs else ("" if avec_son else LISEZ_SEUL)
    if gauche:
        f_ref = _police_serif("italique" if refs else "", 22)
        d.text((x_txt, y_pied), _couper(gauche, f_ref, CADRE[2] - x_txt - MARGE - 140)[0], font=f_ref, fill=GRIS, anchor="lm")
    if n > 1:
        d.text((CADRE[2] - MARGE, y_pied), f"{k} / {n}", font=_police_serif("", 22), fill=GRIS, anchor="rm")
    return im


def pages_du_texte(t: dict[str, Any], duree_son: float | None) -> list[Page]:
    """Les pages minutées d'un texte (avec ou sans son)."""
    texte = str(t.get("text") or "")
    return minuter(paginer(texte), duree_son, sum(1 for n, _ in lignes(texte) if n is not None))
