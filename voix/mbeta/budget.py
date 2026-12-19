"""Ordre n° 55 (base n° 45) — le budget de minutes GitHub du robot de la voix.

actions_budget() → {utilisees, limite} : les minutes du mois calendaire (d'après job_runs) et la limite
(app_settings.github_minutes_month). À 85 % de la limite, le robot ne fabrique plus de sons ce mois-ci
(les signalements restent en attente). Un passage dure 45 minutes au plus. Le mode contrôle demande en plus
qu'il reste au moins 300 minutes, et continue là où il s'était arrêté (fichier de progression gardé en cache).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SEUIL = 0.85
MINUTES_CONTROLE = 300
DUREE_MAX_S = 45 * 60
# Ordre n° 56 : dans le dépôt public (minutes GitHub illimitées), pas de budget et 5 h 30 au plus par passage.
DUREE_MAX_PUBLIC_S = 5.5 * 3600


def depot_public() -> bool:
    """ROBOTS_DEPOT=public : les robots tournent dans le dépôt public profdomi-robots."""
    return os.environ.get("ROBOTS_DEPOT", "").strip().lower() == "public"
MSG_BUDGET = "Budget de minutes GitHub atteint : reprise le 1er du mois."
MSG_CONTROLE = "Mode contrôle : il reste moins de 300 minutes GitHub ce mois-ci : contrôle remis au mois prochain."
FICHIER_PROGRES = "VOIX_CONTROLE_PROGRES"


@dataclass(frozen=True)
class Budget:
    utilisees: float
    limite: float

    @property
    def atteint(self) -> bool:
        return self.limite > 0 and self.utilisees >= SEUIL * self.limite

    @property
    def restant(self) -> float:
        return max(0.0, self.limite - self.utilisees)

    @property
    def controle_permis(self) -> bool:
        return not self.atteint and (self.limite <= 0 or self.restant >= MINUTES_CONTROLE)

    def texte(self) -> str:
        return f"Minutes GitHub du mois : {self.utilisees:.0f} sur {self.limite:.0f} ({self.utilisees / self.limite:.0%})" if self.limite > 0 else ""


def lire_budget(sb: Any) -> Budget | None:
    """actions_budget() ; fonction absente ou réponse illisible : None (le robot continue comme avant).
    Dépôt public : None (le budget ne concerne que les minutes du dépôt privé)."""
    if depot_public():
        return None
    try:
        v = sb.appeler("actions_budget")
    except Exception:  # noqa: BLE001
        return None
    if isinstance(v, list) and v:
        v = v[0]
    if not isinstance(v, dict):
        return None
    try:
        return Budget(float(v.get("utilisees") or 0), float(v.get("limite") or 0))
    except (TypeError, ValueError):
        return None


def duree_passage(limite_heures: float) -> float:
    """Un passage dure 45 minutes au plus (5 h 30 dans le dépôt public) ; la limite demandée peut être plus courte."""
    return min(limite_heures * 3600, DUREE_MAX_PUBLIC_S if depot_public() else DUREE_MAX_S)


# ---------------------------------------------------------------- Mode contrôle : la progression d'un tour à l'autre


def chemin_progres() -> Path:
    return Path(os.environ.get(FICHIER_PROGRES) or Path(__file__).resolve().parent.parent / ".controle-progres.json")


def lire_progres(chemin: Path | None = None) -> set[str]:
    """Les sons déjà réécoutés dans le tour en cours (clés des fichiers)."""
    c = chemin or chemin_progres()
    try:
        v = json.loads(c.read_text(encoding="utf-8"))
        return {str(x) for x in v.get("faits", [])} if isinstance(v, dict) else set()
    except (OSError, ValueError):
        return set()


def lire_a_refaire(chemin: Path | None = None) -> set[str]:
    """Ordre n° 90 (« Contrôle et réparation ») : les identifiants douteux pas encore refaits (passage précédent)."""
    c = chemin or chemin_progres()
    try:
        v = json.loads(c.read_text(encoding="utf-8"))
        return {str(x) for x in v.get("a_refaire", [])} if isinstance(v, dict) else set()
    except (OSError, ValueError):
        return set()


def ecrire_progres(faits: set[str], chemin: Path | None = None, a_refaire: set[str] | None = None) -> None:
    """Garde la progression du tour ; `a_refaire` None : la liste des douteux à refaire déjà gardée ne change pas."""
    c = chemin or chemin_progres()
    garde = lire_a_refaire(c) if a_refaire is None else a_refaire
    c.parent.mkdir(parents=True, exist_ok=True)
    c.write_text(json.dumps({"faits": sorted(faits), **({"a_refaire": sorted(garde)} if garde else {})}), encoding="utf-8")
