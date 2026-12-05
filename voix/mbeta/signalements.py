"""Sons signalés depuis la classe (ordre n° 47, mise à jour de la base n° 37).

Au début de chaque passage, les identifiants signalés (audio_reports_open_ids, clé serveur) s'ajoutent aux éléments
à refaire. Un son signalé, refait et validé par l'écoute, est marqué refait (audio_reports_done). Un son refait mais
encore douteux reste signalé : il sera retenté au passage suivant.
"""
from __future__ import annotations

from typing import Any, Iterable


def ids_signales(sb: Any) -> frozenset[str]:
    """Les identifiants des sons signalés et pas encore refaits. Fonction absente ou en erreur : aucun."""
    try:
        data = sb.appeler("audio_reports_open_ids")
    except Exception:  # noqa: BLE001  (base pas encore à jour : on continue sans)
        return frozenset()
    if not isinstance(data, list):
        return frozenset()
    out = set()
    for x in data:
        v = x.get("element_id") or x.get("id") if isinstance(x, dict) else x
        if v:
            out.add(str(v))
    return frozenset(out)


def refaits_a_marquer(signales: Iterable[str], reussis: Iterable[str]) -> list[str]:
    """Les sons signalés refaits avec succès (et validés par l'écoute), dans l'ordre, sans doublon."""
    s = set(signales)
    vus: list[str] = []
    for i in reussis:
        if i in s and i not in vus:
            vus.append(i)
    return vus


def marquer_refaits(sb: Any, ids: list[str]) -> bool:
    """audio_reports_done(p_ids). Renvoie False en cas d'erreur (les signalements restent ouverts)."""
    if not ids:
        return True
    try:
        sb.appeler("audio_reports_done", {"p_ids": ids})
        return True
    except Exception:  # noqa: BLE001
        return False
