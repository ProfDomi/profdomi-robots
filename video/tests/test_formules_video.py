"""Ordre n° 48 — les formules dans la vidéo : image mathtext (blanc craie, fond transparent), sinon le texte dit."""
import pytest

pytest.importorskip("matplotlib")

from video.formules import image_formule, repli, vers_mathtext  # noqa: E402
from video.images import CRAIE, HAUTEUR, LARGEUR, NUIT, _jetons, image  # noqa: E402


def test_formule_en_image_transparente_blanc_craie():
    im = image_formule("x^2 + 3x - 4 = 0", 54, CRAIE)
    assert im is not None and im.mode == "RGBA" and im.width > im.height > 10
    # Fond transparent : les coins ne sont pas peints ; l'encre est blanc craie.
    assert im.getpixel((0, 0))[3] == 0
    encre = [im.getpixel((x, y)) for x in range(im.width) for y in range(im.height) if im.getpixel((x, y))[3] > 250]
    assert encre and all(abs(a - b) <= 2 for a, b in zip(encre[0][:3], CRAIE))


def test_chimie_et_ecritures_de_katex():
    assert vers_mathtext(r"\ce{2H2 + O2 -> 2H2O}") == r"2\mathrm{H}_{2} + \mathrm{O}_{2} \rightarrow 2\mathrm{H}_{2}\mathrm{O}"
    assert vers_mathtext(r"\dfrac{1}{2}\,\text{cm}") == r"\frac{1}{2}\,\mathrm{cm}"
    assert image_formule(r"\ce{2H2 + O2 -> 2H2O}", 54, CRAIE) is not None


def test_repli_sur_le_texte_dit():
    tex = r"\begin{cases} x + y = 3 \\ x - y = 1 \end{cases}"
    assert image_formule(tex, 54, CRAIE) is None  # mathtext ne connaît pas les systèmes
    jetons = _jetons(f"Résoudre ${tex}$.", 54)
    mots = " ".join(v for g, v in jetons if g == "mot")
    assert repli(tex) == "le système x plus y égale 3 et x moins y égale 1"
    assert repli(tex) in mots


def test_image_de_l_etape_avec_formules_et_sans_formule():
    im = image("Résoudre $x^2 + 3x - 4 = 0$ dans $\\mathbb{R}$.", "ProfDomi — Mathématiques", None)
    assert im.size == (LARGEUR, HAUTEUR)
    seule = image("On a : $$x = \\frac{-b}{2a}$$", "ProfDomi", None)
    assert seule.getpixel((LARGEUR // 2, HAUTEUR - 40)) == NUIT
    # Sans formule : le dessin habituel (matplotlib n'est pas utilisé).
    assert image("Bonjour.", "ProfDomi", None).size == (LARGEUR, HAUTEUR)
