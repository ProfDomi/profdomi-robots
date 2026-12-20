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


# ---------------------------------------------------------------- Ordre n° 94 : progression gardée au fil de l'eau
#
# Le 19 décembre, GitHub a perdu sa machine après 4 h 15 : le cache n'est gardé qu'à la fin du job, et la progression
# du passage a été perdue. Désormais, la progression est écrite après chaque son terminé (écriture atomique), et
# recopiée dans le stockage (seau privé « voix-reference », chemin ci-dessous) : un passage suivant, même sur une
# autre machine, reprend là où le précédent s'était arrêté. Le fichier ne contient que des identifiants et des clés
# de fichiers (aucun texte de leçon).

SEAU_PROGRES = "voix-reference"
CHEMIN_PROGRES_STOCKAGE = "robots/voix-progression.json"
_miroir: dict[str, Any] = {"fonction": None, "echecs": 0, "envois": 0}


def activer_miroir(fonction: Any) -> None:
    """`fonction(octets)` recopie la progression dans le stockage après chaque écriture (None : copie locale seule)."""
    _miroir.update(fonction=fonction, echecs=0, envois=0)


def miroir_echecs() -> int:
    return int(_miroir["echecs"])


def _contenu(chemin: Path) -> dict[str, Any] | None:
    try:
        v = json.loads(chemin.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def ecrire_progres(faits: set[str], chemin: Path | None = None, a_refaire: set[str] | None = None) -> None:
    """Garde la progression du tour ; `a_refaire` None : la liste des douteux à refaire déjà gardée ne change pas.
    Ordre n° 94 : écriture atomique (un arrêt brutal ne laisse jamais un fichier à moitié écrit), horodatée (`maj`),
    puis recopiée dans le stockage si le miroir est actif (un échec n'arrête pas le robot : il est compté)."""
    import time

    c = chemin or chemin_progres()
    garde = lire_a_refaire(c) if a_refaire is None else a_refaire
    c.parent.mkdir(parents=True, exist_ok=True)
    donnees = json.dumps({"faits": sorted(faits), **({"a_refaire": sorted(garde)} if garde else {}), "maj": round(time.time(), 3)}).encode("utf-8")
    tmp = c.with_name(c.name + ".tmp")
    tmp.write_bytes(donnees)
    os.replace(tmp, c)
    if _miroir["fonction"] is not None:
        try:
            _miroir["fonction"](donnees)
            _miroir["envois"] += 1
        except Exception:  # noqa: BLE001
            _miroir["echecs"] += 1


def restaurer_progres(lire_stockage: Any, chemin: Path | None = None) -> bool:
    """Ordre n° 94 : au début d'un passage, reprend la copie du stockage si elle est plus récente que la copie locale
    (cache de GitHub absent ou ancien, machine perdue). `lire_stockage()` → octets ou None. Renvoie True si reprise."""
    c = chemin or chemin_progres()
    try:
        brut = lire_stockage()
        distant = json.loads(brut.decode("utf-8")) if brut else None
    except Exception:  # noqa: BLE001
        return False
    if not isinstance(distant, dict):
        return False
    local = _contenu(c)
    if local is not None and float(local.get("maj") or 0) >= float(distant.get("maj") or 0):
        return False
    c.parent.mkdir(parents=True, exist_ok=True)
    tmp = c.with_name(c.name + ".tmp")
    tmp.write_text(json.dumps(distant), encoding="utf-8")
    os.replace(tmp, c)
    return True
