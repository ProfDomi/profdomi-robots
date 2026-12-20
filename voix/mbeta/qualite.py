"""Contrôle des fins de phrases : le modèle a-t-il coupé la phrase trop tôt ?

Chatterbox écrit parfois « forcing EOS token » (fin de phrase forcée) avec la raison :
- token_repetition / alignment_repetition : le modèle se répétait → la fin a pu être avalée (douteux) ;
- long_tail seul : le texte était entièrement lu, le modèle continuait après → on coupe la traîne
  (pas douteux par défaut ; réglage « compter_long_tail »).
Une durée anormalement courte pour le nombre de caractères est aussi un signe de phrase coupée.
"""
from __future__ import annotations

import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any, Iterator

LOGGER_CHATTERBOX = "chatterbox"


@dataclass(frozen=True)
class Evaluation:
    douteux: bool
    raisons: tuple[str, ...]
    ecart: float  # écart au débit cible (caractères par seconde) : plus petit = plus cohérent
    taux: float | None = None  # ordre n° 47 : taux d'erreur de mots à l'écoute (None : pas jugé)
    entendu: str = ""  # ce que l'écoute a entendu
    fin_parole: float | None = None  # ordre n° 90 : fin du dernier mot reconnu (secondes), pour couper la traîne
    bruits: tuple[Any, ...] = ()  # ordre n° 90 : passages sans mot mais avec de l'énergie (mbeta.bruit.Passage)
    mots: tuple[Any, ...] = ()  # ordre n° 94 : bornes des mots reconnus (pour couper un bruit entre deux mots)

    @property
    def bruit_s(self) -> float:
        """Ordre n° 94 : la durée totale de bruit (le choix du meilleur essai préfère le moins bruité)."""
        return round(sum(float(getattr(p, "duree", 0.0)) for p in self.bruits), 3)


def avec_ecoute(ev: Evaluation, taux: float | None, douteux: bool, entendu: str, raison: str) -> Evaluation:
    """Ajoute le verdict de l'écoute (ordre n° 47) à l'évaluation des fins de phrases."""
    raisons = ev.raisons + ((raison,) if douteux else ())
    return Evaluation(douteux=ev.douteux or douteux, raisons=raisons, ecart=ev.ecart, taux=taux, entendu=entendu, fin_parole=ev.fin_parole, bruits=ev.bruits,
                      mots=ev.mots)


def avec_bruit(ev: Evaluation, fin_parole: float | None, passages: list[Any], raison: str, mots: Any = ()) -> Evaluation:
    """Ordre n° 90 : la fin de la parole (traîne) et les passages de bruit ; un bruit rend le morceau douteux."""
    raisons = ev.raisons + ((raison,) if passages and raison not in ev.raisons else ())
    return replace(ev, douteux=ev.douteux or bool(passages), raisons=raisons, fin_parole=fin_parole, bruits=tuple(passages), mots=tuple(mots))


def _vrai(message: str, nom: str) -> bool:
    m = re.search(rf"{nom}=(?:tensor\()?(True|False)", message)
    return bool(m and m.group(1) == "True")


def fin_forcee_douteuse(messages: list[str], compter_long_tail: bool = False) -> bool:
    """Vrai si un avertissement « forcing EOS » laisse penser que la fin de phrase a été avalée."""
    for msg in messages:
        if "forcing EOS" not in msg:
            continue
        if _vrai(msg, "token_repetition") or _vrai(msg, "alignment_repetition"):
            return True
        if compter_long_tail and _vrai(msg, "long_tail"):
            return True
    return False


def duree_anormale(nb_caracteres: int, duree_s: float, cps_max: float) -> bool:
    """Vrai si le son est trop court pour ce texte (plus de `cps_max` caractères par seconde)."""
    if nb_caracteres <= 0:
        return False
    if duree_s <= 0:
        return True
    return nb_caracteres / duree_s > cps_max


def evaluer(nb_caracteres: int, duree_s: float, messages: list[str], reglages_reprise: dict[str, Any]) -> Evaluation:
    raisons: list[str] = []
    if fin_forcee_douteuse(messages, bool(reglages_reprise.get("compter_long_tail", False))):
        raisons.append("fin forcée par le modèle")
    if duree_anormale(nb_caracteres, duree_s, float(reglages_reprise.get("caracteres_par_seconde_max", 25))):
        raisons.append("durée trop courte")
    cible = float(reglages_reprise.get("caracteres_par_seconde_cible", 16))
    debit = nb_caracteres / duree_s if duree_s > 0 else float("inf")
    return Evaluation(douteux=bool(raisons), raisons=tuple(raisons), ecart=abs(debit - cible))


def choisir_meilleur(essais: list[tuple[Evaluation, Any]]) -> tuple[Evaluation, Any]:
    """Le meilleur essai : d'abord un essai non douteux, puis (ordre n° 94) le moins de bruit, puis le plus petit taux
    d'erreur à l'écoute, puis la durée la plus cohérente."""
    return min(essais, key=lambda e: (e[0].douteux, e[0].bruit_s, e[0].taux if e[0].taux is not None else 0.0, e[0].ecart))


class _Collecteur(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.messages.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


@contextmanager
def avertissements_du_modele() -> Iterator[list[str]]:
    """Récupère les avertissements de Chatterbox pendant une génération."""
    collecteur = _Collecteur()
    logger = logging.getLogger(LOGGER_CHATTERBOX)
    logger.addHandler(collecteur)
    try:
        yield collecteur.messages
    finally:
        logger.removeHandler(collecteur)
