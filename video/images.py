"""Une image 1280 × 720 par étape : tableau bleu nuit, police Kalam, bandeau, médaillon du professeur (ordre n° 41)."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from video.formules import a_formule, image_formule, morceaux, repli

LARGEUR, HAUTEUR = 1280, 720
NUIT = (20, 33, 61)  # #14213D
CRAIE = (245, 245, 240)
ORANGE = (242, 140, 40)  # #F28C28
BANDEAU = (12, 22, 44)
ASSETS = Path(__file__).resolve().parent / "assets"
POLICE = ASSETS / "Kalam-Regular.woff"
POLICE_GRAS = ASSETS / "Kalam-Bold.woff"
A_TOI = "À toi : fais l’exercice"


def police(taille: int, gras: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(POLICE_GRAS if gras else POLICE), taille)


def couper(texte: str, f: ImageFont.FreeTypeFont, largeur: int) -> list[str]:
    """Passe à la ligne sans couper les mots (un mot trop long reste seul sur sa ligne)."""
    lignes: list[str] = []
    for paragraphe in (texte or "").split("\n"):
        courante = ""
        for mot in paragraphe.split():
            essai = f"{courante} {mot}".strip()
            if f.getlength(essai) <= largeur or not courante:
                courante = essai
            else:
                lignes.append(courante)
                courante = mot
        lignes.append(courante)
    return [x for x in lignes if x] or [""]


def ajuster(texte: str, largeur: int, hauteur: int, maxi: int = 56, mini: int = 22, gras: bool = False) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """La plus grande taille où le texte tient dans la zone (réduit s'il est trop long)."""
    taille = maxi
    while True:
        f = police(taille, gras)
        lignes = couper(texte, f, largeur)
        if len(lignes) * int(taille * 1.35) <= hauteur or taille <= mini:
            if taille <= mini:
                # Toujours trop long : on coupe proprement avec « … ».
                n = max(1, hauteur // int(taille * 1.35))
                if len(lignes) > n:
                    lignes = lignes[:n]
                    lignes[-1] = lignes[-1].rstrip(" .,;:") + " …"
            return f, lignes
        taille -= 2


def medaillon(portrait: bytes | None, nom: str, taille: int = 150) -> Image.Image:
    """Portrait rond du professeur, ou son initiale s'il n'a pas de portrait."""
    masque = Image.new("L", (taille, taille), 0)
    ImageDraw.Draw(masque).ellipse((0, 0, taille - 1, taille - 1), fill=255)
    if portrait:
        try:
            img = ImageOps.fit(Image.open(BytesIO(portrait)).convert("RGB"), (taille, taille))
        except Exception:  # portrait illisible : l'initiale
            img = None
    else:
        img = None
    if img is None:
        img = Image.new("RGB", (taille, taille), ORANGE)
        d = ImageDraw.Draw(img)
        lettre = (nom.replace("M. ", "").replace("Mme ", "").strip()[:1] or "P").upper()
        f = police(int(taille * 0.55), True)
        d.text((taille / 2, taille / 2), lettre, font=f, fill=NUIT, anchor="mm")
    rond = Image.new("RGBA", (taille, taille))
    rond.paste(img, (0, 0), masque)
    return rond


def image(texte: str, bandeau: str, professeur: Image.Image | None, titre: bool = False, essentiel: bool = False) -> Image.Image:
    """Le tableau d'une étape."""
    im = Image.new("RGB", (LARGEUR, HAUTEUR), NUIT)
    d = ImageDraw.Draw(im)
    # Bandeau du haut : « ProfDomi — Matière — Classe — Leçon n° X ».
    d.rectangle((0, 0, LARGEUR, 64), fill=BANDEAU)
    d.text((32, 32), bandeau, font=police(28, True), fill=ORANGE, anchor="lm")
    # Cadre du tableau.
    d.rounded_rectangle((24, 84, LARGEUR - 24, HAUTEUR - 24), radius=18, outline=(70, 86, 120), width=3)
    x0, gauche = 64, 64
    if professeur is not None:
        im.paste(professeur, (LARGEUR - 64 - professeur.width, HAUTEUR - 56 - professeur.height), professeur)
    largeur = LARGEUR - gauche - 64 - (170 if professeur is not None else 0)
    # Ordre n° 48 : un texte avec des formules (dessinées par mathtext, sinon dites).
    if a_formule(texte):
        _avec_formules(im, texte, x0, largeur, HAUTEUR - 84 - 24 - 80, maxi=64 if titre else 54, gras=titre or essentiel)
        return im
    f, lignes = ajuster(texte, largeur, HAUTEUR - 84 - 24 - 80, maxi=64 if titre else 54, gras=titre or essentiel)
    pas = int(f.size * 1.35)
    y = 84 + max(30, (HAUTEUR - 84 - 24 - len(lignes) * pas) // 2)
    for ligne in lignes:
        d.text((x0, y), ligne, font=f, fill=CRAIE)
        y += pas
    return im


# ---------------------------------------------------------------- Ordre n° 48 : formules

def _jetons(texte: str, taille: int) -> list[tuple[str, object]]:
    """Mots, formules (images) et retours à la ligne ; une formule seule sur sa ligne a sa propre ligne."""
    out: list[tuple[str, object]] = []
    for p in morceaux(texte):
        if isinstance(p, str):
            for k, ligne in enumerate(p.split("\n")):
                if k:
                    out.append(("ligne", None))
                out.extend(("mot", m) for m in ligne.split())
            continue
        dessin = image_formule(p.tex, int(taille * 1.25) if p.seule else taille, CRAIE)
        if dessin is None:  # non prise en charge : son texte dit
            out.extend(("mot", m) for m in repli(p.tex).split())
        elif p.seule:
            out.extend([("ligne", None), ("seule", dessin), ("ligne", None)])
        else:
            out.append(("formule", dessin))
    return out


def _lignes(jetons, f, largeur: int):
    espace = f.getlength(" ")
    lignes, courante, w = [], [], 0.0
    for genre, v in jetons:
        if genre == "ligne":
            if courante:
                lignes.append(courante)
            courante, w = [], 0.0
            continue
        lw = f.getlength(v) if genre == "mot" else v.width
        if courante and w + espace + lw > largeur:
            lignes.append(courante)
            courante, w = [], 0.0
        courante.append((genre, v, lw))
        w += (espace if len(courante) > 1 else 0) + lw
    if courante:
        lignes.append(courante)
    return lignes


def _avec_formules(im: Image.Image, texte: str, x0: int, largeur: int, hauteur: int, maxi: int, gras: bool) -> None:
    taille = maxi
    while True:
        f = police(taille, gras)
        lignes = _lignes(_jetons(texte, taille), f, largeur)
        hauteurs = [max([int(taille * 1.35)] + [v.height + 12 for g, v, _ in l if g != "mot"]) for l in lignes]
        if sum(hauteurs) <= hauteur or taille <= 22:
            break
        taille -= 2
    d = ImageDraw.Draw(im)
    espace = f.getlength(" ")
    y = 84 + max(30, (HAUTEUR - 84 - 24 - sum(hauteurs)) // 2)
    for ligne, h in zip(lignes, hauteurs):
        if y + h > HAUTEUR - 24:
            break
        total = sum(lw for _, _, lw in ligne) + espace * (len(ligne) - 1)
        x = x0 + (largeur - total) / 2 if len(ligne) == 1 and ligne[0][0] == "seule" else x0
        for genre, v, lw in ligne:
            if genre == "mot":
                d.text((x, y + h / 2), v, font=f, fill=CRAIE, anchor="lm")
            else:
                im.paste(v, (int(x), int(y + (h - v.height) / 2)), v)
            x += lw + espace
        y += h


def figure(contenu: bytes, legende: str | None, source: str | None = None) -> Image.Image:
    """Ordre n° 53 : pendant la description, l'image occupe l'écran, centrée sans être déformée, la légende en bas."""
    im = Image.new("RGB", (LARGEUR, HAUTEUR), NUIT)
    bas = 84 if (legende or source) else 0
    with Image.open(BytesIO(contenu)) as brute:
        source_im = ImageOps.exif_transpose(brute).convert("RGB")
    zone_l, zone_h = LARGEUR - 48, HAUTEUR - 48 - bas
    echelle = min(zone_l / source_im.width, zone_h / source_im.height)
    taille = (max(1, round(source_im.width * echelle)), max(1, round(source_im.height * echelle)))
    image_ok = source_im.resize(taille, Image.LANCZOS)
    x, y = (LARGEUR - taille[0]) // 2, 24 + (zone_h - taille[1]) // 2
    d = ImageDraw.Draw(im)
    d.rectangle((x - 8, y - 8, x + taille[0] + 8, y + taille[1] + 8), fill=(255, 255, 255))  # cadre blanc, comme au tableau
    im.paste(image_ok, (x, y))
    if legende:
        f, lignes = ajuster(legende, LARGEUR - 96, 56, maxi=34, mini=20, gras=True)
        d.text((LARGEUR // 2, HAUTEUR - bas // 2 - (10 if source else 0)), lignes[0] if len(lignes) == 1 else " ".join(lignes), font=f, fill=CRAIE, anchor="mm")
    if source:
        d.text((LARGEUR // 2, HAUTEUR - 16), f"Source : {source}", font=police(18), fill=(190, 198, 214), anchor="mm")
    return im


def png(im: Image.Image) -> bytes:
    out = BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()
