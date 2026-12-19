"""Vérification par l'écoute (ordre n° 47) : le son dit-il bien le texte ?

Chatterbox « dérape » parfois (syllabes mélangées, débit étrange, sons sans sens) sans que le contrôle des fins de
phrases le voie. On retranscrit chaque son avec faster-whisper (processeur, int8), puis on compare au texte lu, mot à
mot, après normalisation (minuscules, sans accents ni ponctuation, nombres en lettres des deux côtés). Le taux
d'erreur de mots (distance d'édition sur les mots ÷ nombre de mots du texte) décide : au-delà de `ecoute_taux_max`,
le son est douteux et entre dans la boucle des nouveaux essais.

faster-whisper n'est importé qu'au dernier moment : les tests n'en ont pas besoin.
"""
from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any

RAISON = "l'écoute ne retrouve pas le texte"
DEFAUTS = {"ecoute_active": True, "ecoute_modele": "small", "ecoute_taux_max": 0.35, "ecoute_mots_min": 3}


def reglages_ecoute(reglages: dict[str, Any]) -> dict[str, Any]:
    """Les réglages de l'écoute (fichier de réglages de la voix), avec des valeurs prudentes par défaut."""
    r = {**DEFAUTS, **{k: v for k, v in dict(reglages.get("ecoute", {}) or {}).items() if not str(k).startswith("_")}}
    r["ecoute_active"] = r["ecoute_active"] is True or str(r["ecoute_active"]).lower() in ("true", "oui", "1")
    r["ecoute_taux_max"] = float(r["ecoute_taux_max"])
    r["ecoute_mots_min"] = int(r["ecoute_mots_min"])
    return r


# ---------------------------------------------------------------- Langue (comme la dictée du site)

def langue_de_matiere(nom: str | None) -> str:
    """Anglais → en, Espagnol → es, Allemand → de ; sinon français."""
    n = _sans_accents((nom or "").lower())
    if "anglais" in n:
        return "en"
    if "espagnol" in n:
        return "es"
    if "allemand" in n:
        return "de"
    return "fr"


# ---------------------------------------------------------------- Nombres en lettres

_UNITES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize"]
_DIZAINES = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _moins_de_cent(n: int) -> str:
    if n <= 16:
        return _UNITES[n]
    if n < 20:
        return "dix " + _UNITES[n - 10]
    d, u = divmod(n, 10)
    if d in (7, 9):  # soixante-dix…, quatre-vingt-dix…
        base = "soixante" if d == 7 else "quatre vingt"
        reste = 10 + u
        lien = " et " if d == 7 and u == 1 else " "
        return base + lien + _moins_de_cent(reste)
    if d == 8:
        return "quatre vingt" + ("s" if u == 0 else " " + _UNITES[u])
    if u == 0:
        return _DIZAINES[d]
    return _DIZAINES[d] + (" et un" if u == 1 else " " + _UNITES[u])


def _moins_de_mille(n: int) -> str:
    c, r = divmod(n, 100)
    if not c:
        return _moins_de_cent(r)
    tete = "cent" if c == 1 else _UNITES[c] + " cent" + ("s" if r == 0 else "")
    return tete if r == 0 else f"{tete} {_moins_de_cent(r)}"


def nombre_fr(n: int) -> str:
    """Un entier en lettres (français, jusqu'à 999 999 999)."""
    if n < 1000:
        return _moins_de_mille(n)
    if n < 1_000_000:
        m, r = divmod(n, 1000)
        tete = "mille" if m == 1 else _moins_de_mille(m) + " mille"
        return tete if r == 0 else f"{tete} {_moins_de_mille(r)}"
    m, r = divmod(n, 1_000_000)
    tete = ("un million" if m == 1 else _moins_de_mille(m) + " millions")
    return tete if r == 0 else f"{tete} {nombre_fr(r)}"


# ---------------------------------------------------------------- Normalisation et taux d'erreur de mots

def _sans_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def mots(texte: str, langue: str = "fr") -> list[str]:
    """Mots comparables : minuscules, sans accents ni ponctuation ; nombres en lettres (français) des deux côtés."""
    t = texte.lower().replace("’", "'").replace("œ", "oe").replace("æ", "ae")
    if langue == "fr":
        t = re.sub(r"\d+", lambda m: f" {nombre_fr(int(m.group()))} " if len(m.group()) <= 9 else m.group(), t)
    t = _sans_accents(t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return t.split()


def distance_mots(a: list[str], b: list[str]) -> int:
    """Distance d'édition (insertions, suppressions, substitutions) entre deux listes de mots."""
    prec = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cour = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            cour[j] = min(prec[j] + 1, cour[j - 1] + 1, prec[j - 1] + (x != y))
        prec = cour
    return prec[-1]


def taux_erreur(texte: str, entendu: str, langue: str = "fr") -> float:
    """Taux d'erreur de mots : distance d'édition ÷ nombre de mots du texte (0 = identique)."""
    ref, hyp = mots(texte, langue), mots(entendu, langue)
    if not ref:
        return 0.0 if not hyp else 1.0
    return distance_mots(ref, hyp) / len(ref)


@dataclass(frozen=True)
class Jugement:
    douteux: bool
    taux: float | None  # None : trop peu de mots pour juger sur l'écoute
    entendu: str


def juger(texte: str, entendu: str, reglages_e: dict[str, Any], langue: str = "fr") -> Jugement:
    """Douteux si le taux dépasse `ecoute_taux_max` ; en dessous de `ecoute_mots_min` mots, on ne juge pas (durée seule)."""
    if len(mots(texte, langue)) < int(reglages_e["ecoute_mots_min"]):
        return Jugement(False, None, entendu)
    t = taux_erreur(texte, entendu, langue)
    return Jugement(t > float(reglages_e["ecoute_taux_max"]), t, entendu)


MASQUE = "texte masqué (journal public)"


def apercu(t: str, n: int = 60) -> str:
    """Un court extrait pour le compte rendu. Ordre n° 56 : dans le dépôt public, les journaux sont lisibles par tous :
    aucun texte de leçon n'y est écrit (seulement les identifiants)."""
    import os

    if os.environ.get("ROBOTS_DEPOT", "").strip().lower() == "public":
        return MASQUE
    t = " ".join((t or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- L'écouteur (faster-whisper)

class Ecouteur:
    """Retranscrit un son (tableau float32 mono, ou fichier) avec faster-whisper, sur le processeur en int8."""

    def __init__(self, modele: str = "small", dossier: str | None = None) -> None:
        from faster_whisper import WhisperModel

        debut = time.monotonic()
        self.modele_nom = modele
        self.modele = WhisperModel(modele, device="cpu", compute_type="int8", download_root=dossier or os.environ.get("VOIX_ECOUTE_DIR") or None)
        self.chargement_s = time.monotonic() - debut
        self.temps_s = 0.0  # temps total passé à écouter
        self.nombre = 0

    def _texte(self, entree: Any, langue: str) -> str:
        return self._ecouter(entree, langue, False)[0]

    def _ecouter(self, entree: Any, langue: str, avec_mots: bool) -> tuple[str, list[tuple[float, float, str]]]:
        """Le texte entendu et, si demandé (ordre n° 90 : word_timestamps=True), chaque mot : (début, fin, mot entendu)."""
        debut = time.monotonic()
        segments, _info = self.modele.transcribe(entree, language=langue, beam_size=1, vad_filter=False, condition_on_previous_text=False, word_timestamps=avec_mots)
        textes, bornes = [], []
        for s in segments:
            textes.append(s.text.strip())
            for w in (getattr(s, "words", None) or []) if avec_mots else []:
                if w.start is not None and w.end is not None:
                    bornes.append((float(w.start), float(w.end), str(getattr(w, "word", "") or "")))
        self.temps_s += time.monotonic() - debut
        self.nombre += 1
        return " ".join(textes).strip(), bornes

    @staticmethod
    def _en_16k(son: Any, sr: int):
        import numpy as np

        x = np.asarray(son, dtype=np.float32)
        if sr != 16000 and len(x):
            n = int(round(len(x) * 16000 / sr))
            x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
        return x

    def transcrire_mots(self, son: Any, sr: int, langue: str = "fr") -> tuple[str, list[tuple[float, float, str]]]:
        """Ordre n° 90 : le texte entendu et les bornes des mots (secondes, mêmes temps que le son donné)."""
        return self._ecouter(self._en_16k(son, sr), langue, True)

    def ecouter_fichier(self, chemin: str, langue: str = "fr"):
        """Ordre n° 90 (mode « controle ») : un MP3 déjà fabriqué → (texte, bornes des mots, son à 16 kHz, 16000)."""
        from faster_whisper import decode_audio

        son = decode_audio(chemin, sampling_rate=16000)
        texte, bornes = self._ecouter(son, langue, True)
        return texte, bornes, son, 16000

    def transcrire(self, son: Any, sr: int, langue: str = "fr") -> str:
        """Un son en mémoire (le modèle attend 16 kHz : rééchantillonnage simple)."""
        return self._texte(self._en_16k(son, sr), langue)

    def transcrire_fichier(self, chemin: str, langue: str = "fr") -> str:
        """Un fichier MP3 déjà fabriqué (mode « controle »)."""
        return self._texte(chemin, langue)
