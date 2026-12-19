"""Ordre n° 50 — suivi des robots GitHub (mise à jour de la base n° 40), avec la clé serveur.

Ordre n° 56 : les robots tournent dans le dépôt public profdomi-robots (ROBOTS_DEPOT=public).

- journal : job_run_log(p_job, p_started, p_minutes, p_items, p_status, p_details) à la fin d'un passage
  (voix, courriels, video). Les minutes sont la durée réelle, arrondie à la minute au-dessus (comme GitHub les compte).
- entretien : usage_check_alerts(), puis le nettoyage des fichiers des comptes supprimés
  (storage_cleanup_next → suppression par l'API de stockage → storage_cleanup_done). Un fichier déjà absent compte comme effacé.
  Ordre n° 92 (base n° 77) : puis promo_storage_cleanup() et l'effacement, dans le seau « publicite », des fichiers renvoyés
  (vidéos publicitaires expirées, médias sources). Les journaux n'affichent que des nombres.

Ne fait jamais échouer le robot : toujours le code de sortie 0 (les étapes ont aussi continue-on-error).
Secrets (jamais affichés) : SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY.

    python voix/suivi.py journal --job courriels --debut 2026-11-29T10:07:03Z --items 12 --statut ok
    python voix/suivi.py entretien
    python voix/suivi.py signe-de-vie
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone
from typing import Any, Protocol

JOBS = ("voix", "courriels", "video")
STATUTS = ("ok", "erreur", "rien")
LOT_NETTOYAGE = 200
BUCKET_PUBLICITE = "publicite"
LOT_EFFACEMENT = 100  # chemins par appel de suppression


def lire_date(iso: str) -> datetime:
    d = datetime.fromisoformat(iso.strip().replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def minutes_facturees(debut: str | datetime, fin: datetime | None = None) -> int:
    """Durée réelle arrondie à la minute au-dessus ; au moins 1 minute (comme GitHub)."""
    d = lire_date(debut) if isinstance(debut, str) else debut
    f = fin or datetime.now(timezone.utc)
    return max(1, math.ceil(max(0.0, (f - d).total_seconds()) / 60))


def statut_de(issue: str | None, items: int) -> str:
    """Issue d'une étape GitHub (success, failure, cancelled, skipped) → ok, erreur ou rien."""
    if issue in ("failure", "cancelled"):
        return "erreur"
    if issue == "skipped":
        return "rien"
    return "ok" if items > 0 else "rien"


class Base(Protocol):
    def rpc(self, fonction: str, args: dict[str, Any]) -> Any: ...
    def effacer(self, bucket: str, chemins: list[str]) -> bool: ...


class Supabase:
    def __init__(self, url: str, cle: str) -> None:
        import requests

        self.url = url.rstrip("/")
        self._s = requests.Session()
        self._s.headers.update({"apikey": cle, "Authorization": f"Bearer {cle}", "Content-Type": "application/json"})

    def rpc(self, fonction: str, args: dict[str, Any]) -> Any:
        r = self._s.post(f"{self.url}/rest/v1/rpc/{fonction}", data=json.dumps(args), timeout=60)
        if r.status_code >= 300:
            raise RuntimeError(f"{fonction} : {r.status_code}")
        return r.json() if r.content else None

    def effacer(self, bucket: str, chemins: list[str]) -> bool:
        """Supprime des fichiers ; un fichier absent n'est pas une erreur (l'API ne le renvoie simplement pas)."""
        r = self._s.delete(f"{self.url}/storage/v1/object/{bucket}", data=json.dumps({"prefixes": chemins}), timeout=60)
        return r.status_code < 300 or r.status_code == 404


def depot_public() -> bool:
    """ROBOTS_DEPOT=public : passage d'un robot du dépôt public (minutes GitHub illimitées)."""
    return os.environ.get("ROBOTS_DEPOT", "").strip().lower() == "public"


def journal(base: Base, job: str, debut: str, minutes: int, items: int, statut: str, details: dict[str, Any] | None = None) -> None:
    """job_run_log. Ordre n° 56 : dans le dépôt public, minutes = 0 (le budget et la page Consommation ne comptent que
    les minutes du dépôt privé) ; la durée réelle va dans details.minutes_reelles, avec details.depot = « public »."""
    if job not in JOBS or statut not in STATUTS:
        raise ValueError(f"job ou statut inconnu : {job}, {statut}")
    details = dict(details or {})
    if depot_public():
        details.update(minutes_reelles=int(minutes), depot="public")
        minutes = 0
    base.rpc("job_run_log", {"p_job": job, "p_started": lire_date(debut).isoformat(), "p_minutes": int(minutes), "p_items": int(items), "p_status": statut, "p_details": details})


def _fichier(r: dict[str, Any]) -> tuple[Any, str | None, str | None]:
    """Une ligne de storage_cleanup_next (base n° 40) : id, bucket, path."""
    ident = r.get("id")
    bucket = r.get("bucket")
    chemin = r.get("path")
    return ident, (str(bucket) if bucket else None), (str(chemin) if chemin else None)


def nettoyer(base: Base, limite: int = LOT_NETTOYAGE) -> tuple[int, int]:
    """Efface les fichiers en file (comptes supprimés). Renvoie (effacés, en échec)."""
    lignes = base.rpc("storage_cleanup_next", {"p_limit": limite}) or []
    par_bucket: dict[str, list[tuple[Any, str]]] = {}
    faits: list[Any] = []
    for r in lignes if isinstance(lignes, list) else []:
        ident, bucket, chemin = _fichier(r)
        if ident is None:
            continue
        if not bucket or not chemin:
            faits.append(ident)  # rien à effacer : on vide la file
            continue
        par_bucket.setdefault(bucket, []).append((ident, chemin))
    echecs = 0
    for bucket, fichiers in par_bucket.items():
        try:
            ok = base.effacer(bucket, [c for _, c in fichiers])
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            faits += [i for i, _ in fichiers]
        else:
            echecs += len(fichiers)
    if faits:
        base.rpc("storage_cleanup_done", {"p_ids": faits})
    return len(faits), echecs


def cles_publicite(reponse: Any) -> list[str]:
    """La réponse de promo_storage_cleanup() : plusieurs lignes {video_id, keys: [...]} (base n° 77), dont les clés sont
    réunies ; accepte aussi {keys: [...]}, une liste de chemins ou des lignes {key|path}.
    Seulement des chemins relatifs du seau (sans « .. » ni « / » au début), sans doublon."""
    if isinstance(reponse, dict):
        reponse = [reponse]
    brutes: list[Any] = []
    for x in reponse if isinstance(reponse, list) else []:
        if isinstance(x, dict) and "keys" in x:
            brutes.extend(x.get("keys") or [])
        elif isinstance(x, dict):
            brutes.append(x.get("key") or x.get("path"))
        else:
            brutes.append(x)
    out: list[str] = []
    for cle in brutes:
        if isinstance(cle, str):
            cle = cle.strip()
            if cle and not cle.startswith("/") and ".." not in cle.split("/") and cle not in out:
                out.append(cle)
    return out


def nettoyer_publicite(base: Base) -> tuple[int, int]:
    """promo_storage_cleanup() (clé serveur) puis effacement des fichiers renvoyés dans « publicite ». (effacés, en échec)."""
    cles = cles_publicite(base.rpc("promo_storage_cleanup", {}))
    faits = echecs = 0
    for i in range(0, len(cles), LOT_EFFACEMENT):
        lot = cles[i : i + LOT_EFFACEMENT]
        try:
            ok = base.effacer(BUCKET_PUBLICITE, lot)
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            faits += len(lot)
        else:
            echecs += len(lot)
    return faits, echecs


def entretien(base: Base) -> dict[str, Any]:
    """Alertes de consommation puis nettoyage des fichiers ; chaque partie peut échouer sans gêner l'autre."""
    out: dict[str, Any] = {}
    try:
        out["alertes"] = int(base.rpc("usage_check_alerts", {}) or 0)
    except Exception as e:  # noqa: BLE001
        out["alertes_erreur"] = str(e)
    try:
        out["effaces"], out["echecs"] = nettoyer(base)
    except Exception as e:  # noqa: BLE001
        out["nettoyage_erreur"] = str(e)
    try:
        out["publicite_effaces"], out["publicite_echecs"] = nettoyer_publicite(base)
    except Exception as e:  # noqa: BLE001 - jamais le message (il pourrait citer un chemin) : seulement le type
        out["publicite_erreur"] = type(e).__name__
    return out


def signe_de_vie(base: Base) -> bool:
    """Ordre n° 56 : une lecture légère chaque heure, pour que la base gratuite ne se mette jamais en pause."""
    try:
        base.rpc("courriels_status", {})
        return True
    except Exception:  # noqa: BLE001
        return False


def _items(args: argparse.Namespace) -> int:
    if args.items is not None:
        return int(args.items)
    if args.items_fichier and os.path.exists(args.items_fichier):
        try:
            with open(args.items_fichier, encoding="utf-8") as f:
                d = json.load(f)
                return int(d.get("items", d.get("sons", 0)))
        except Exception:  # noqa: BLE001
            return 0
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Suivi des robots ProfDomi (ordre n° 50).")
    sous = p.add_subparsers(dest="action", required=True)
    j = sous.add_parser("journal")
    j.add_argument("--job", required=True, choices=JOBS)
    j.add_argument("--debut", required=True)
    j.add_argument("--minutes-en-plus", type=int, default=0, help="minutes d'un autre job du même passage")
    j.add_argument("--debut-job", help="début de CE job (minutes), si --debut est le début du passage")
    j.add_argument("--items", type=int)
    j.add_argument("--items-fichier")
    j.add_argument("--issue", default="success", help="issue de l'étape principale (success, failure, cancelled, skipped)")
    j.add_argument("--statut", choices=STATUTS)
    j.add_argument("--details", default="")
    m = sous.add_parser("minutes")
    m.add_argument("--debut", required=True)
    sous.add_parser("entretien")
    sous.add_parser("signe-de-vie")
    args = p.parse_args(argv)
    if args.action == "minutes":
        print(minutes_facturees(args.debut))
        return 0
    url, cle = os.environ.get("SUPABASE_URL", "").strip(), os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not cle:
        print("Suivi : secrets absents, rien n'est noté.")
        return 0
    try:
        base = Supabase(url, cle)
        if args.action == "journal":
            items = _items(args)
            statut = args.statut or statut_de(args.issue, items)
            minutes = minutes_facturees(args.debut_job or args.debut) + max(0, args.minutes_en_plus)
            journal(base, args.job, args.debut, minutes, items, statut, {"note": args.details} if args.details else {})
            print(f"Suivi : passage « {args.job} » noté ({minutes} min{' réelles, 0 compté (dépôt public)' if depot_public() else ''}, {items} élément(s), {statut}).")
        elif args.action == "signe-de-vie":
            print("Suivi : la base répond." if signe_de_vie(base) else "Suivi : la base ne répond pas.")
        else:
            r = entretien(base)
            print(f"Suivi : {r.get('alertes', 0)} alerte(s) ; {r.get('effaces', 0)} fichier(s) effacé(s), {r.get('echecs', 0)} en échec.")
            # Ordre n° 92 : seulement des nombres (jamais un chemin ni un nom).
            print(f"Publicité : {r.get('publicite_effaces', 0)} fichier(s) effacé(s), {r.get('publicite_echecs', 0)} en échec"
                  + (" ; nettoyage non fait." if "publicite_erreur" in r else "."))
    except Exception as e:  # noqa: BLE001 - jamais d'échec du robot (et jamais de clé dans le message)
        print(f"Suivi : non noté ({type(e).__name__}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
