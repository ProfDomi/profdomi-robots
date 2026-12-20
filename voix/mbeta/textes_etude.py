"""Ordre n° 98 (base n° 79) — les textes d'étude (table lesson_texts) lus par le professeur virtuel.

Un texte dont `read_aloud` est vrai est lu dans sa langue (`lang`, sinon celle de la matière), paragraphe par
paragraphe, avec une pause de 0,6 s entre deux paragraphes ; chaque paragraphe passe ensuite par la fabrication
habituelle (phrase par phrase, écoute, bruits, traîne, 3 essais au plus).

Les numéros de ligne ne sont jamais lus : le site les affiche seulement dans la marge (ils ne sont pas dans le texte).
Un texte collé avec ses propres numéros en début de ligne (« 5 Un enfant… ») est reconnu et ses numéros ne sont pas
lus non plus. Mêmes règles de lignes que le site (studyTexts.ts) : les lignes vides séparent les paragraphes et ne
sont pas numérotées.

Aucun texte d'étude n'apparaît dans les journaux (dépôt public) : seulement son identifiant et des nombres.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from .langues import langue_valide, morceaux_de_langue, texte_d_empreinte
from .texte import empreinte, normaliser

TABLE = "lesson_texts"
COLONNES = "id,section_id,sort_order,text,lang,read_aloud,audio_key,audio_text_hash"
# Pause entre deux paragraphes (une constante : la changer refait les sons des textes, pas les autres).
PAUSE_PARAGRAPHES_MS = 600
# Pause entre deux morceaux de langue dans un même paragraphe (comme `pause_langues_ms`).
PAUSE_LANGUES_MS = 120
# Ce que dit le professeur avant le texte (le même texte que le site : READ_INTRO).
LISEZ = "Lisez attentivement le texte."
PAS_DE_LIGNE = 5
# Remplace l'extrait dans les journaux publics.
SANS_EXTRAIT = "texte d’étude (non affiché)"

_NUMERO = re.compile(r"^\s*(\d{1,4})[ \t]+(?=\S)")


def normaliser_texte(texte: str | None) -> str:
    """Comme normaliseStudyText (site) : fins de ligne unifiées, espaces de fin retirés, pas de ligne vide aux bouts."""
    t = (texte or "").replace("\r\n", "\n").replace("\r", "\n")
    t = "\n".join(re.sub(r"[ \t]+$", "", l) for l in t.split("\n"))
    return t.strip("\n")


def lignes(texte: str | None) -> list[tuple[int | None, str]]:
    """Comme textLines (site) : (numéro, ligne) ; une ligne vide n'a pas de numéro."""
    out: list[tuple[int | None, str]] = []
    n = 0
    for l in normaliser_texte(texte).split("\n"):
        if not l.strip():
            out.append((None, ""))
            continue
        n += 1
        out.append((n, l))
    return out


def numero_affiche(n: int | None) -> int | None:
    """Le numéro écrit dans la marge : toutes les 5 lignes seulement."""
    return n if n and n % PAS_DE_LIGNE == 0 else None


def nombre_de_lignes(texte: str | None) -> int:
    return sum(1 for n, _ in lignes(texte) if n is not None)


def secondes_de_lecture(nb_lignes: int) -> int:
    """Comme readingSeconds (site) : environ 15 s par bloc de 10 lignes, 15 s au moins."""
    return max(1, -(-int(nb_lignes) // 10)) * 15


def sans_numeros_colles(texte: str | None) -> str:
    """Retire les numéros de ligne collés avec le texte (« 5 Un enfant court… »), jamais un nombre du texte.

    Un numéro n'est retiré que s'il est égal au numéro de sa ligne (lignes vides non comptées), et seulement si au
    moins deux lignes sont ainsi numérotées (« 1789 fut… » en tête d'un texte reste lu)."""
    ls = lignes(texte)
    numerotees = [i for i, (n, l) in enumerate(ls) if n is not None and (m := _NUMERO.match(l)) and int(m.group(1)) == n]
    if len(numerotees) < 2:
        return normaliser_texte(texte)
    a_retirer = set(numerotees)
    return "\n".join(_NUMERO.sub("", l, count=1) if i in a_retirer else l for i, (_, l) in enumerate(ls))


def paragraphes(texte: str | None) -> list[str]:
    """Les paragraphes lus (séparés par une ligne vide), sans numéros de ligne.

    Dans un paragraphe, les retours à la ligne viennent de la mise en page de l'extrait (lignes numérotées) : ils sont
    lus comme des espaces, sans ajouter de point au milieu d'une phrase. Un mot coupé en fin de ligne (« por- / tion »)
    est recollé sans espace."""
    out = []
    for bloc in re.split(r"\n\s*\n", sans_numeros_colles(texte)):
        morceaux = [l.strip() for l in bloc.split("\n") if l.strip()]
        if not morceaux:
            continue
        p = morceaux[0]
        for l in morceaux[1:]:
            p = p + l if re.search(r"\w-$", p) else f"{p} {l}"
        out.append(p)
    return out


def preparer_texte(ligne: dict[str, Any], langue: str, regles, reglages) -> tuple[str, str, tuple[tuple[str, str], ...], tuple[int, ...]] | None:
    """(texte normalisé, empreinte, morceaux (texte, langue), pause avant chaque morceau en ms) ; None : rien à lire.

    Chaque paragraphe donne un ou plusieurs morceaux (un par langue balisée « [[en:…]] ») ; une pause de 0,6 s précède
    chaque nouveau paragraphe. L'empreinte tient compte des paragraphes, de la langue et de la pause : elle ne peut
    jamais être celle d'une phrase de leçon (pas de réutilisation croisée)."""
    morceaux: list[tuple[str, str]] = []
    pauses: list[int] = []
    pour_empreinte: list[str] = []
    for p in paragraphes(str(ligne.get("text") or "")):
        a_lire = []
        for l, t in morceaux_de_langue(p, langue):
            n = normaliser(t, regles if l == "fr" else [])
            if n:
                a_lire.append((n, l))
        if not a_lire:
            continue
        for k, m in enumerate(a_lire):
            pauses.append(0 if not morceaux and not k else (PAUSE_PARAGRAPHES_MS if not k else PAUSE_LANGUES_MS))
            morceaux.append(m)
        pour_empreinte.append(texte_d_empreinte([(l, t) for t, l in a_lire], langue))
    if not morceaux:
        return None
    norm = " ".join(t for t, _ in morceaux)
    contenu = f"[texte d’étude · {langue} · pause {PAUSE_PARAGRAPHES_MS} ms]\n" + "\n\n".join(pour_empreinte)
    return norm, empreinte(contenu, reglages), tuple(morceaux), tuple(pauses)


def a_lire(lignes_textes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les textes dont la lecture est demandée."""
    return [t for t in lignes_textes if t.get("read_aloud") is True]


def langue_du_texte(ligne: dict[str, Any], langue_matiere: str) -> str:
    return langue_valide(ligne.get("lang"), langue_matiere)
