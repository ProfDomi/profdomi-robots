"""Ordre n° 49 — les langues vivantes : chaque morceau du texte est lu dans sa langue.

Balise du Markdown restreint (même règle que le site) : « [[en:present perfect]] »
(langues : fr, en, es, de). Le reste du texte est dans la langue de l'élément (colonne `lang`, sinon celle de la matière).

Empreinte : un texte sans balise, dans une matière en français, garde exactement la même empreinte qu'avant.
Sinon, l'empreinte tient compte de la langue de chaque morceau.
"""
from __future__ import annotations

import re
from typing import Any

LANGUES = ("fr", "en", "es", "de")
_BALISE = re.compile(r"\[\[(fr|en|es|de):((?:(?!\]\]).)+?)\]\]", re.S)


def langue_valide(v: Any, defaut: str = "fr") -> str:
    v = str(v or "").strip().lower()
    return v if v in LANGUES else defaut


def a_balise(texte: str | None) -> bool:
    return bool(_BALISE.search(texte or ""))


def sans_balises(texte: str) -> str:
    """Le texte sans les balises (le contenu est gardé)."""
    return _BALISE.sub(lambda m: m.group(2), texte or "")


def morceaux_de_langue(texte: str, base: str) -> list[tuple[str, str]]:
    """[(langue, texte brut)] : la langue de l'élément, puis chaque « [[xx:…]] » dans sa langue (morceaux voisins réunis)."""
    out: list[tuple[str, str]] = []

    def ajouter(langue: str, t: str) -> None:
        if not t:
            return
        if out and out[-1][0] == langue:
            out[-1] = (langue, out[-1][1] + t)
        else:
            out.append((langue, t))

    pos = 0
    for m in _BALISE.finditer(texte or ""):
        ajouter(base, texte[pos : m.start()])
        ajouter(m.group(1), m.group(2))
        pos = m.end()
    ajouter(base, (texte or "")[pos:])
    return [(l, t) for l, t in out if t.strip() and re.search(r"\w", t)]


def texte_d_empreinte(morceaux: list[tuple[str, str]], base: str) -> str:
    """Le texte qui entre dans l'empreinte : le texte seul pour du français sans balise (comme avant)."""
    if base == "fr" and all(l == "fr" for l, _ in morceaux):
        return " ".join(t for _, t in morceaux)
    return " ".join(f"[[{l}:{t}]]" for l, t in morceaux)
