"""Ordre n° 54 — les tracés pas à pas dans la vidéo.

Choix le plus simple : une image fixe par étape, qui montre le tracé jusqu'à cette étape (les objets de l'étape en cours
en trait plus épais), pendant le son de l'étape ; la phrase de l'étape est écrite en bas. Pas d'animation du trait
dans la vidéo : le montage reste celui des autres étapes (une image + un son), sans calcul supplémentaire.

Les courbes sont calculées par un petit analyseur écrit à la main (le même langage que le site), jamais par eval.
"""
from __future__ import annotations

import math
from typing import Any

from PIL import Image, ImageDraw

from video.images import CRAIE, HAUTEUR, LARGEUR, NUIT, ajuster, police

COULEURS = {"blanc": (248, 250, 252), "orange": (251, 146, 60), "jaune": (253, 224, 71), "vert": (74, 222, 128), "bleu": (125, 211, 252)}
FONCTIONS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "ln": math.log, "log": math.log10, "exp": math.exp, "abs": abs}


class ErreurExpression(ValueError):
    pass


def _jetons(src: str) -> list[tuple[str, Any]]:
    out, i = [], 0
    while i < len(src):
        c = src[i]
        if c == " ":
            i += 1
        elif c.isdigit() or (c in ".," and i + 1 < len(src) and src[i + 1].isdigit()):
            j = i
            while j < len(src) and (src[j].isdigit() or src[j] in ".,"):
                j += 1
            out.append(("n", float(src[i:j].replace(",", "."))))
            i = j
        elif "a" <= c <= "z":
            j = i
            while j < len(src) and "a" <= src[j] <= "z":
                j += 1
            out.append(("m", src[i:j]))
            i = j
        elif c in "+-*/^()":
            out.append(("o", c))
            i += 1
        else:
            raise ErreurExpression(c)
    return out


def analyser(src: str):
    """Arbre de l'expression (tuples) ; lève ErreurExpression."""
    js = _jetons(src or "")
    p = [0]

    def voir():
        return js[p[0]] if p[0] < len(js) else None

    def prendre():
        j = voir()
        p[0] += 1
        return j

    def somme():
        a = produit()
        while voir() in (("o", "+"), ("o", "-")):
            a = (prendre()[1], a, produit())
        return a

    def produit():
        a = unaire()
        while voir() in (("o", "*"), ("o", "/")):
            a = (prendre()[1], a, unaire())
        return a

    def unaire():
        if voir() in (("o", "-"), ("o", "+")):
            s = prendre()[1]
            a = unaire()
            return ("neg", a) if s == "-" else a
        return puissance()

    def puissance():
        a = atome()
        if voir() == ("o", "^"):
            prendre()
            return ("^", a, unaire())
        return a

    def atome():
        j = prendre()
        if j is None:
            raise ErreurExpression("fin")
        if j[0] == "n":
            return ("n", j[1])
        if j == ("o", "("):
            a = somme()
            if prendre() != ("o", ")"):
                raise ErreurExpression(")")
            return a
        if j[0] == "m":
            if j[1] == "x":
                return ("x",)
            if j[1] == "pi":
                return ("n", math.pi)
            if j[1] == "e":
                return ("n", math.e)
            if j[1] in FONCTIONS and prendre() == ("o", "("):
                a = somme()
                if prendre() != ("o", ")"):
                    raise ErreurExpression(")")
                return ("f", j[1], a)
        raise ErreurExpression(str(j[1]))

    arbre = somme()
    if p[0] != len(js):
        raise ErreurExpression("suite")
    return arbre


def valeur(a, x: float) -> float:
    """Valeur de l'arbre en x (nan si elle n'existe pas)."""
    try:
        t = a[0]
        if t == "n":
            return a[1]
        if t == "x":
            return x
        if t == "neg":
            return -valeur(a[1], x)
        if t == "f":
            return float(FONCTIONS[a[1]](valeur(a[2], x)))
        u, v = valeur(a[1], x), valeur(a[2], x)
        if t == "+":
            return u + v
        if t == "-":
            return u - v
        if t == "*":
            return u * v
        if t == "/":
            return u / v if v != 0 else math.inf
        r = u**v
        return r if isinstance(r, float) else float("nan")
    except (ValueError, OverflowError, ZeroDivisionError, TypeError):
        return float("nan")


def _noms(spec: dict, jusqu_a: int) -> dict[str, tuple[float, float]]:
    out = {}
    for e in (spec.get("etapes") or [])[: jusqu_a + 1]:
        for o in e.get("objets") or []:
            if o.get("type") == "point" and o.get("nom"):
                out[str(o["nom"]).strip()] = (float(o["x"]), float(o["y"]))
    return out


def _ref(r, noms):
    if isinstance(r, str):
        return noms.get(r.strip())
    if isinstance(r, list) and len(r) == 2:
        return (float(r[0]), float(r[1]))
    return None


def _clip(p, q, r, tmin=-math.inf, tmax=math.inf):
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = tmin, tmax
    for pp, qq in ((-dx, p[0] - r["xmin"]), (dx, r["xmax"] - p[0]), (-dy, p[1] - r["ymin"]), (dy, r["ymax"] - p[1])):
        if pp == 0:
            if qq < 0:
                return None
            continue
        t = qq / pp
        if pp < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
    if not (t0 <= t1) or math.isinf(t0) or math.isinf(t1):
        return None
    return (p[0] + t0 * dx, p[1] + t0 * dy), (p[0] + t1 * dx, p[1] + t1 * dy)


def image(spec: dict, etape: int, dit: str, legende: str | None = None) -> Image.Image:
    """L'image de l'étape `etape` : tout le tracé jusqu'à elle ; ce que dit le professeur en bas."""
    im = Image.new("RGB", (LARGEUR, HAUTEUR), NUIT)
    d = ImageDraw.Draw(im)
    r = spec["repere"]
    bas = 110
    zl, zh = LARGEUR - 80, HAUTEUR - 40 - bas
    dx, dy = r["xmax"] - r["xmin"], r["ymax"] - r["ymin"]
    k = min(zl / dx, zh / dy)
    w, h = dx * k, dy * k
    x0, y0 = (LARGEUR - w) / 2, 20 + (zh - h) / 2
    px = lambda x: x0 + (x - r["xmin"]) * k  # noqa: E731
    py = lambda y: y0 + (r["ymax"] - y) * k  # noqa: E731
    P = lambda p: (px(p[0]), py(p[1]))  # noqa: E731
    pas_x, pas_y = r.get("pas_x") or 1, r.get("pas_y") or 1
    while dx / pas_x > 20:
        pas_x *= 2
    while dy / pas_y > 20:
        pas_y *= 2
    if r.get("grille", True):
        v = math.ceil(r["xmin"] / pas_x) * pas_x
        while v <= r["xmax"]:
            d.line((px(v), y0, px(v), y0 + h), fill=(45, 62, 98))
            v += pas_x
        v = math.ceil(r["ymin"] / pas_y) * pas_y
        while v <= r["ymax"]:
            d.line((x0, py(v), x0 + w, py(v)), fill=(45, 62, 98))
            v += pas_y
    if r.get("axes", True):
        ax, ay = min(max(0, r["xmin"]), r["xmax"]), min(max(0, r["ymin"]), r["ymax"])
        d.line((x0, py(ay), x0 + w, py(ay)), fill=(200, 205, 215), width=2)
        d.line((px(ax), y0, px(ax), y0 + h), fill=(200, 205, 215), width=2)
    f_nom = police(26, gras=True)
    for i, e in enumerate((spec.get("etapes") or [])[: etape + 1]):
        epais = 5 if i == etape else 3
        for j, o in enumerate(e.get("objets") or []):
            noms = _noms({"etapes": spec["etapes"][:i] + [{"objets": e["objets"][:j]}]}, i)
            c = COULEURS.get(o.get("couleur") or "blanc", COULEURS["blanc"])
            t = o.get("type")
            nom = str(o.get("nom") or "").strip()
            try:
                if t == "point":
                    x, y = P((float(o["x"]), float(o["y"])))
                    d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=c)
                    if nom:
                        d.text((x + 10, y - 34), nom, font=f_nom, fill=c)
                elif t == "texte":
                    d.text(P((float(o["x"]), float(o["y"]))), str(o.get("texte") or ""), font=f_nom, fill=c, anchor="mm")
                elif t in ("segment", "droite", "demi_droite", "vecteur"):
                    p, q = _ref(o.get("de"), noms), _ref(o.get("a"), noms)
                    if not p or not q or p == q:
                        continue
                    b = _clip(p, q, r) if t == "droite" else _clip(p, q, r, 0) if t == "demi_droite" else _clip(p, q, r, 0, 1)
                    if not b:
                        continue
                    a1, a2 = P(b[0]), P(b[1])
                    d.line((a1, a2), fill=c, width=epais)
                    if t == "vecteur":
                        ang = math.atan2(a2[1] - a1[1], a2[0] - a1[0])
                        for s in (2.6, -2.6):
                            d.line((a2, (a2[0] + 18 * math.cos(ang + s), a2[1] + 18 * math.sin(ang + s))), fill=c, width=epais)
                    if nom:
                        d.text(((a1[0] + a2[0]) / 2 + 8, (a1[1] + a2[1]) / 2 - 34), nom, font=f_nom, fill=c)
                elif t == "cercle":
                    ctr = _ref(o.get("centre"), noms)
                    if ctr and float(o.get("rayon") or 0) > 0:
                        x, y = P(ctr)
                        rr = float(o["rayon"]) * k
                        d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=c, width=epais)
                elif t == "polygone":
                    pts = [_ref(p, noms) for p in o.get("points") or []]
                    if len(pts) >= 3 and all(pts):
                        d.polygon([P(p) for p in pts], outline=c, width=epais)
                elif t in ("courbe", "aire"):
                    arbre = analyser(str(o.get("expr") or ""))
                    de = max(r["xmin"], float(o["de"]) if o.get("de") is not None else r["xmin"])
                    a = min(r["xmax"], float(o["a"]) if o.get("a") is not None else r["xmax"])
                    morceau: list[tuple[float, float]] = []
                    tous: list[tuple[float, float]] = []
                    for n in range(401):
                        x = de + (a - de) * n / 400
                        y = valeur(arbre, x)
                        if math.isfinite(y) and r["ymin"] - dy * 0.05 <= y <= r["ymax"] + dy * 0.05:
                            morceau.append(P((x, y)))
                            tous.append((x, min(r["ymax"], max(r["ymin"], y))))
                        else:
                            if len(morceau) > 1 and t == "courbe":
                                d.line(morceau, fill=c, width=epais, joint="curve")
                            morceau = []
                    if len(morceau) > 1 and t == "courbe":
                        d.line(morceau, fill=c, width=epais, joint="curve")
                    if t == "aire" and tous:
                        zero = min(r["ymax"], max(r["ymin"], 0))
                        couche = Image.new("RGBA", im.size, (0, 0, 0, 0))
                        ImageDraw.Draw(couche).polygon([P((de, zero)), *[P(p) for p in tous], P((a, zero))], fill=(*c, 70))
                        im.paste(couche, (0, 0), couche)
                        d = ImageDraw.Draw(im)
            except (ErreurExpression, KeyError, TypeError, ValueError):
                continue  # objet incomplet : non dessiné (la vidéo continue)
    texte = dit or legende or ""
    if texte:
        f, lignes = ajuster(texte, LARGEUR - 120, bas - 20, maxi=34, mini=20)
        d.multiline_text((LARGEUR // 2, HAUTEUR - bas // 2 - 6), "\n".join(lignes[:3]), font=f, fill=CRAIE, anchor="mm", align="center")
    return im
