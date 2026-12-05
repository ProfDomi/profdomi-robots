"""Ce que M. Beta dit pour les titres de parties, les énoncés d'exercices et la fiche de la leçon."""
from __future__ import annotations

from typing import Any

ORDINAUX_FEMININS = [
    "Première", "Deuxième", "Troisième", "Quatrième", "Cinquième", "Sixième", "Septième", "Huitième",
    "Neuvième", "Dixième", "Onzième", "Douzième", "Treizième", "Quatorzième", "Quinzième",
    "Seizième", "Dix-septième", "Dix-huitième", "Dix-neuvième", "Vingtième",
]
ROMAINS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}

PREFIXES_EXERCICE = {
    "application": "Exercice d'application.",
    "entrainement": "Exercice d'entraînement.",
    "prononciation": "Exercice de prononciation.",  # ordre n° 49
}

PARTIES_FICHE = ("titre", "objectifs", "situation", "consigne")


def texte_dit(ligne: dict[str, Any], colonne: str) -> str | None:
    """Ordre n° 48 : ce que dit le professeur, corrigé par l'enseignant (colonne vide ou absente : None)."""
    v = ligne.get(colonne)
    return str(v) if isinstance(v, str) and v.strip() else None


def texte_phrase(ligne: dict[str, Any]) -> str:
    """Phrase ou exemple : le texte dit (spoken_text) s'il existe, sinon le texte écrit."""
    return texte_dit(ligne, "spoken_text") or str(ligne.get("text") or "")


def texte_figure(ligne: dict[str, Any]) -> str:
    """Ordre n° 53 : une image se lit par sa description (spoken_text), sinon par sa légende (caption)."""
    return str(ligne.get("spoken_text") or "").strip() or str(ligne.get("caption") or "").strip()


def romain_vers_entier(code: str) -> int | None:
    """« IV » → 4 ; None si ce n'est pas un nombre romain."""
    code = (code or "").strip().upper()
    if not code or any(c not in ROMAINS for c in code):
        return None
    total = 0
    for i, c in enumerate(code):
        v = ROMAINS[c]
        total += -v if i + 1 < len(code) and ROMAINS[code[i + 1]] > v else v
    return total


def _fr(prefixe: str, langue: str) -> str:
    """Ordre n° 49 : dans une leçon d'une autre langue, les mots du site (« Première partie », « Exercice… ») restent en français."""
    return prefixe if langue == "fr" else f"[[fr:{prefixe}]]"


def texte_partie(section: dict[str, Any], langue: str = "fr") -> str:
    """Titre de partie tel que M. Beta le dit.

    INTRO → « Introduction », CONCL → « Conclusion » ;
    niveau 1 → « Première partie : … » (d'après le numéro romain) ;
    niveaux 2 à 4 → « A. … », « 1. … », « a. … ».
    """
    code = str(section.get("code") or "").strip()
    # Ordre n° 48 : le titre dit (spoken_title), s'il existe, à la place du titre écrit.
    titre = (texte_dit(section, "spoken_title") or str(section.get("title") or "")).strip()
    if section.get("parent_id") is None and int(section.get("level") or 1) == 1:
        if code == "INTRO":
            return _fr("Introduction", langue)
        if code == "CONCL":
            return _fr("Conclusion", langue)
        n = romain_vers_entier(code)
        if n and n <= len(ORDINAUX_FEMININS):
            debut = f"{ORDINAUX_FEMININS[n - 1]} partie"
        else:
            debut = f"Partie {code}" if code else "Partie"
        return f"{_fr(debut + ' :', langue)} {titre}" if titre else _fr(debut, langue)
    return f"{code}. {titre}" if code else titre


def texte_exercice(exercice: dict[str, Any], langue: str = "fr") -> str:
    """Énoncé précédé de « Exercice d'application. » ou « Exercice d'entraînement. » — jamais le corrigé."""
    prefixe = PREFIXES_EXERCICE.get(str(exercice.get("type") or ""), "Exercice.")
    enonce = (texte_dit(exercice, "spoken_statement") or str(exercice.get("statement") or "")).strip()
    return f"{_fr(prefixe, langue)} {enonce}" if enonce else ""


def textes_fiche(lecon: dict[str, Any]) -> dict[str, str]:
    """Textes de la fiche ; un champ vide n'a pas de son (absent du résultat)."""
    out: dict[str, str] = {}
    titre = str(lecon.get("title") or "").strip()
    if titre:
        n = lecon.get("number")
        out["titre"] = f"Leçon {n} : {titre}" if n is not None else titre
    for partie, champ, intro in (
        ("objectifs", "objectives", "Objectifs de la leçon."),
        ("situation", "learning_situation", "Situation d'apprentissage."),
        ("consigne", "situation_instruction", "Consigne."),
    ):
        texte = str(lecon.get(champ) or "").strip()
        if texte:
            out[partie] = f"{intro} {texte}"
    return out
