"""Préparation du texte prononcé par M. Beta : normalisation, découpage, empreinte."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .langues import a_balise, sans_balises
from .parle import Formule, a_formule, parler_texte
from .parle import decouper as decouper_formules

DOSSIER = Path(__file__).resolve().parent.parent

ORDINAUX = [
    "Premièrement", "Deuxièmement", "Troisièmement", "Quatrièmement", "Cinquièmement",
    "Sixièmement", "Septièmement", "Huitièmement", "Neuvièmement", "Dixièmement",
    "Onzièmement", "Douzièmement", "Treizièmement", "Quatorzièmement", "Quinzièmement",
    "Seizièmement", "Dix-septièmement", "Dix-huitièmement", "Dix-neuvièmement", "Vingtièmement",
]

# Symboles décoratifs supprimés (ils ne se prononcent pas).
DECORATIFS = re.compile(r"[✓✔✗✘•◦▪▫●○■□►▶◆◇★☆→⇒➜➤✦✧❖※¤§¶|_~*#`^]|<<|>>|[«»“”„]")


def charger_regles(chemin: Path | None = None) -> list[dict[str, Any]]:
    """Lit voix/prononciation.json (liste des remplacements)."""
    chemin = chemin or DOSSIER / "prononciation.json"
    with open(chemin, encoding="utf-8") as f:
        return list(json.load(f).get("remplacements", []))


def _ordinal(match: re.Match[str]) -> str:
    n = int(match.group(1))
    mot = ORDINAUX[n - 1] if 1 <= n <= len(ORDINAUX) else f"{n}ièmement"
    return f"{mot}, "


# ---------------------------------------------------------------- Ordre n° 37 : mise en forme (Markdown restreint)

_MISE_EN_FORME = re.compile(
    r"\*\*\S|\S\*\*|\+\+\S|(^|[^*])\*[^\s*][^*]*\*|^#{2,3}\s|^>\s?|^\s*\|.*\|\s*$|\\[\\*+#\->|.!_`\[\]$]",
    re.M,
)
_ECHAPPES = "\\*+#->|.!_`[]$"


def a_mise_en_forme(texte: str) -> bool:
    """Le texte contient-il de la mise en forme (gras, italique, souligné, titres, citations, tableaux) ?"""
    return bool(_MISE_EN_FORME.search(texte or ""))


def sans_mise_en_forme(texte: str) -> str:
    """Texte sans symboles (même règle que toPlainText du site). Un texte sans mise en forme est rendu tel quel."""
    # Ordre n° 49 : « [[en:…]] » → son contenu (la langue sert à la voix, découpée avant).
    if a_balise(texte):
        texte = sans_balises(texte)
    if not a_mise_en_forme(texte):
        return texte
    # Ordre n° 48 : les formules « $…$ » restent intactes (mises de côté, puis remises telles quelles).
    if a_formule(texte):
        formules: list[str] = []
        morceaux = []
        for p in decouper_formules(texte):
            if isinstance(p, Formule):
                formules.append(p.brut)
                morceaux.append(f"\ue002{len(formules) - 1}\ue003")
            else:
                morceaux.append(p)
        net = sans_mise_en_forme("".join(morceaux))
        return re.sub("\ue002(\\d+)\ue003", lambda m: formules[int(m.group(1))], net)
    # Caractères échappés (\*) mis de côté, pour ne pas les prendre pour des marqueurs.
    gardes: list[str] = []

    def garder(m: re.Match[str]) -> str:
        gardes.append(m.group(1))
        return f"\ue000{len(gardes) - 1}\ue001"

    t = re.sub(r"\\([" + re.escape(_ECHAPPES) + r"])", garder, texte.replace("\r\n", "\n"))
    lignes = []
    for ligne in t.split("\n"):
        if re.match(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$", ligne):
            continue  # séparateur d'un tableau
        if re.match(r"^\s*\|.*\|\s*$", ligne):
            ligne = " ; ".join(c.strip() for c in ligne.strip().strip("|").split("|"))
        ligne = re.sub(r"^#{2,3}\s+", "", ligne)
        ligne = re.sub(r"^>\s?", "", ligne)
        lignes.append(ligne)
    t = "\n".join(lignes)
    avant = None
    while avant != t:
        avant = t
        t = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"\1", t)
        t = re.sub(r"\+\+(\S(?:.*?\S)?)\+\+", r"\1", t)
        t = re.sub(r"(?<!\*)\*(\S(?:[^*\n]*?\S)?)\*(?!\*)", r"\1", t)
    return re.sub("\ue000(\\d+)\ue001", lambda m: gardes[int(m.group(1))], t)


def normaliser(texte: str, regles: list[dict[str, Any]] | None = None) -> str:
    """Texte tel que M. Beta doit le dire.

    « M. » → « Monsieur », « 1°) » → « Premièrement, », « etc. » → « et cetera »,
    symboles décoratifs supprimés, retours à la ligne transformés en pauses, espaces simplifiés.
    """
    regles = charger_regles() if regles is None else regles
    # Ordre n° 48 : les formules ($…$, $$…$$, \ce{…}) sont dites en français. Un texte sans formule ne change pas.
    texte = parler_texte(texte)
    # Ordre n° 37 : les symboles de mise en forme ne se disent pas. Seulement si le texte en contient :
    # un texte sans mise en forme garde exactement le même texte normalisé (et la même empreinte).
    texte = sans_mise_en_forme(texte)
    t = texte.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").replace(" ", " ")

    # 1°) 2°) 3°- …  → « Premièrement, »
    t = re.sub(r"(?<!\d)(\d{1,2})\s*°(?:\s*[)\-.:])?", _ordinal, t)

    for regle in regles:
        chercher = str(regle.get("chercher", ""))
        if not chercher:
            continue
        remplacer = str(regle.get("remplacer", ""))
        motif = re.escape(chercher)
        if regle.get("mot_entier", True):
            motif = rf"(?<![\w]){motif}(?![\w])"
        t = re.sub(motif, lambda _m: remplacer, t)

    t = DECORATIFS.sub(" ", t)

    # Retours à la ligne → pause (point si la ligne ne finit pas déjà par une ponctuation).
    lignes = [re.sub(r"[ \t]+", " ", l).strip(" -–—") for l in t.split("\n")]
    lignes = [l.strip() for l in lignes if l.strip()]
    morceaux = []
    for i, ligne in enumerate(lignes):
        if i < len(lignes) - 1 and not re.search(r"[.!?…:;,]$", ligne):
            ligne += "."
        morceaux.append(ligne)
    t = " ".join(morceaux)

    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([.,])", r"\1", t)
    t = re.sub(r"([.!?…]){2,}", lambda m: "…" if "…" in m.group(0) or m.group(0).startswith("..") else m.group(1), t)
    t = re.sub(r",\s*,", ",", t)
    return t.strip()


FIN_PHRASE = re.compile(r"(?<=[.!?…])\s+")
FIN_PROPOSITION = re.compile(r"(?<=[,;:])\s+")


def _coupe_dure(segment: str, maxi: int) -> list[str]:
    """Coupe un segment trop long entre deux mots."""
    out: list[str] = []
    courant = ""
    for mot in segment.split(" "):
        essai = f"{courant} {mot}".strip()
        if len(essai) <= maxi or not courant:
            courant = essai
        else:
            out.append(courant)
            courant = mot
    if courant:
        out.append(courant)
    return out


def _regrouper(parties: list[str], maxi: int) -> list[str]:
    out: list[str] = []
    courant = ""
    for p in parties:
        essai = f"{courant} {p}".strip()
        if len(essai) <= maxi:
            courant = essai
        else:
            if courant:
                out.append(courant)
            courant = p
    if courant:
        out.append(courant)
    return out


def decouper(texte: str, maxi: int = 250) -> list[str]:
    """Découpe un texte normalisé en morceaux d'au plus `maxi` caractères, aux ponctuations."""
    texte = texte.strip()
    if not texte:
        return []
    if len(texte) <= maxi:
        return [texte]
    parties: list[str] = []
    for phrase in FIN_PHRASE.split(texte):
        if len(phrase) <= maxi:
            parties.append(phrase)
            continue
        for prop in _regrouper(FIN_PROPOSITION.split(phrase), maxi):
            parties.extend([prop] if len(prop) <= maxi else _coupe_dure(prop, maxi))
    return _regrouper(parties, maxi)


# Réglages qui n'entrent pas dans l'empreinte (ils améliorent la fabrication sans changer la voix) :
# les modifier ne refait pas les sons déjà prêts.
# Ordre n° 47 : l'écoute (faster-whisper) ne change pas les sons déjà faits.
HORS_EMPREINTE = frozenset({"reprise", "ecoute"})


def decouper_virgules(texte: str, mini: int = 20) -> list[str]:
    """Découpe un morceau aux virgules / points-virgules / deux-points, en évitant les bouts trop courts."""
    parties = [p.strip() for p in FIN_PROPOSITION.split(texte.strip()) if p.strip()]
    out: list[str] = []
    for p in parties:
        if out and (len(out[-1]) < mini or len(p) < mini):
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    return out


def parole_prevue_s(texte: str, caracteres_par_seconde: float = 16.0) -> float:
    """Ordre n° 94 : la durée de parole prévue (16 caractères ≈ 1 seconde)."""
    return len((texte or "").strip()) / max(1.0, float(caracteres_par_seconde))


def decouper_phrases(texte: str, maxi: int = 250, mini: int = 20) -> list[str]:
    """Ordre n° 94 : un long texte fabriqué phrase par phrase (sans regrouper les phrases) ; une phrase plus longue
    que `maxi` est coupée aux virgules, puis en force si besoin. Les bouts de moins de `mini` caractères sont
    accolés à leur voisin (un « Oui. » seul se lit mal). Ainsi, un bruit ne fait refaire que son morceau."""
    out: list[str] = []
    for phrase in (p.strip() for p in FIN_PHRASE.split((texte or "").strip())):
        if not phrase:
            continue
        bouts = [phrase] if len(phrase) <= maxi else decouper_virgules(phrase, mini)
        for b in bouts:
            out.extend([b] if len(b) <= maxi else _coupe_dure(b, maxi))
    fusion: list[str] = []
    for b in out:
        if fusion and (len(fusion[-1]) < mini or len(b) < mini) and len(fusion[-1]) + 1 + len(b) <= maxi:
            fusion[-1] = f"{fusion[-1]} {b}"
        else:
            fusion.append(b)
    return fusion


def decouper_texte(texte: str, reglages: dict[str, Any]) -> list[str]:
    """Ordre n° 94 : au-delà de `decoupage_long_s` (25 s) de parole prévue, phrase par phrase ; sinon comme avant."""
    reprise = dict(reglages.get("reprise", {}) or {})
    maxi = int(reglages.get("morceau_max_caracteres", 250))
    cps = float(reprise.get("caracteres_par_seconde_cible", 16))
    if parole_prevue_s(texte, cps) > float(reprise.get("decoupage_long_s", 25)):
        return decouper_phrases(texte, maxi)
    return decouper(texte, maxi)


def empreinte(texte_normalise: str, reglages: dict[str, Any]) -> str:
    """SHA-256 du texte normalisé, de l'identifiant de voix et des réglages.

    Changer de voix, de réglage ou de texte change l'empreinte (et donc régénère le son).
    """
    voix = str(reglages.get("voix", ""))
    reste = {k: v for k, v in reglages.items() if not str(k).startswith("_") and k not in HORS_EMPREINTE}
    contenu = json.dumps({"texte": texte_normalise, "voix": voix, "reglages": reste}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(contenu.encode("utf-8")).hexdigest()


def charger_reglages(chemin: Path | None = None) -> dict[str, Any]:
    """Lit voix/reglages.json."""
    chemin = chemin or DOSSIER / "reglages.json"
    with open(chemin, encoding="utf-8") as f:
        return dict(json.load(f))
