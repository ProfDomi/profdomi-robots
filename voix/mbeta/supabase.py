"""Accès à Supabase avec la clé secrète du serveur (jamais affichée)."""
from __future__ import annotations

import json
import time
from typing import Any, Iterable
from urllib.parse import quote

import requests


class ErreurSupabase(RuntimeError):
    """Erreur de Supabase, sans jamais contenir la clé."""


def est_jwt(cle: str) -> bool:
    """Ancienne clé « service_role » (JWT : trois parties, commence par eyJ)."""
    return cle.startswith("eyJ") and cle.count(".") == 2


def entetes(cle: str) -> dict[str, str]:
    """En-têtes d'authentification.

    - Ancienne clé service_role (JWT) : apikey + Authorization: Bearer.
    - Nouvelle clé secrète sb_secret_… : apikey seulement (ce n'est pas un JWT).
    """
    h = {"apikey": cle}
    if est_jwt(cle):
        h["Authorization"] = f"Bearer {cle}"
    return h


def morceaux(liste: list[Any], taille: int) -> Iterable[list[Any]]:
    for i in range(0, len(liste), taille):
        yield liste[i : i + taille]


class Supabase:
    def __init__(self, url: str, cle: str, delai: float = 60.0) -> None:
        if not url or not cle:
            raise ErreurSupabase("Adresse ou clé Supabase manquante.")
        self.url = url.rstrip("/")
        self._cle = cle
        self.delai = delai
        self.session = requests.Session()
        self.session.headers.update(entetes(cle))

    def __repr__(self) -> str:  # ne jamais afficher la clé
        return f"Supabase({self.url!r}, cle=***)"

    def _requete(self, methode: str, chemin: str, essais: int = 3, **kw: Any) -> requests.Response:
        derniere: Exception | None = None
        for i in range(essais):
            try:
                r = self.session.request(methode, self.url + chemin, timeout=self.delai, **kw)
                if r.status_code >= 500 or r.status_code == 429:
                    raise ErreurSupabase(f"Supabase indisponible ({r.status_code}).")
                return r
            except (requests.RequestException, ErreurSupabase) as e:
                derniere = e
                time.sleep(2 * (i + 1))
        raise ErreurSupabase(f"Connexion à Supabase impossible : {type(derniere).__name__}.")

    @staticmethod
    def _verifier(r: requests.Response, quoi: str) -> None:
        if r.status_code >= 300:
            try:
                detail = r.json().get("message") or r.json().get("error") or ""
            except ValueError:
                detail = ""
            raise ErreurSupabase(f"{quoi} : refusé par Supabase ({r.status_code}) {detail}".strip())

    # ------------------------------------------------------------ Tables (PostgREST)

    def appeler(self, fonction: str, args: dict[str, Any] | None = None) -> Any:
        """Appelle une fonction de la base (clé serveur), par exemple audio_reports_open_ids."""
        r = self._requete("POST", f"/rest/v1/rpc/{fonction}", json=args or {})
        self._verifier(r, f"Fonction {fonction}")
        return r.json() if r.content else None

    def lire(self, table: str, select: str, filtres: dict[str, str] | None = None, page: int = 1000) -> list[dict[str, Any]]:
        """Lit toutes les lignes (par pages)."""
        out: list[dict[str, Any]] = []
        debut = 0
        while True:
            params = {"select": select, **(filtres or {}), "limit": str(page), "offset": str(debut)}
            r = self._requete("GET", f"/rest/v1/{table}", params=params)
            self._verifier(r, f"Lecture de {table}")
            lot = r.json()
            out.extend(lot)
            if len(lot) < page:
                return out
            debut += page

    def lire_parmi(self, table: str, select: str, colonne: str, valeurs: list[str], taille: int = 80) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for lot in morceaux(sorted(set(valeurs)), taille):
            out.extend(self.lire(table, select, {colonne: f"in.({','.join(lot)})"}))
        return out

    def modifier(self, table: str, ident: str, valeurs: dict[str, Any]) -> list[dict[str, Any]]:
        r = self._requete(
            "PATCH",
            f"/rest/v1/{table}",
            params={"id": f"eq.{ident}"},
            data=json.dumps(valeurs),
            headers={"Content-Type": "application/json", "Prefer": "return=representation"},
        )
        self._verifier(r, f"Mise à jour de {table}")
        return r.json()

    def inserer_ou_modifier(self, table: str, valeurs: dict[str, Any], conflit: str) -> list[dict[str, Any]]:
        """Insère la ligne, ou la met à jour si elle existe déjà (clé `conflit`)."""
        r = self._requete(
            "POST",
            f"/rest/v1/{table}",
            params={"on_conflict": conflit},
            data=json.dumps(valeurs),
            headers={"Content-Type": "application/json", "Prefer": "resolution=merge-duplicates,return=representation"},
        )
        self._verifier(r, f"Enregistrement dans {table}")
        return r.json()

    def utilise(self, table: str, audio_key: str) -> bool:
        r = self._requete("GET", f"/rest/v1/{table}", params={"select": "audio_key", "audio_key": f"eq.{audio_key}", "limit": "1"})
        self._verifier(r, f"Lecture de {table}")
        return len(r.json()) > 0

    # ------------------------------------------------------------ Stockage

    def televerser(self, bucket: str, chemin: str, contenu: bytes, type_mime: str = "audio/mpeg") -> None:
        r = self._requete(
            "POST",
            f"/storage/v1/object/{bucket}/{quote(chemin)}",
            data=contenu,
            headers={"Content-Type": type_mime, "x-upsert": "true", "Cache-Control": "max-age=31536000"},
        )
        self._verifier(r, f"Envoi du fichier {chemin}")

    def telecharger(self, bucket: str, chemin: str) -> bytes:
        r = self._requete("GET", f"/storage/v1/object/{bucket}/{quote(chemin)}")
        self._verifier(r, f"Téléchargement de {bucket}/{chemin}")
        return r.content

    def existe(self, bucket: str, chemin: str) -> bool:
        dossier, _, nom = chemin.rpartition("/")
        r = self._requete(
            "POST",
            f"/storage/v1/object/list/{bucket}",
            data=json.dumps({"prefix": dossier, "search": nom, "limit": 100}),
            headers={"Content-Type": "application/json"},
        )
        self._verifier(r, f"Lecture de l'espace {bucket}")
        return any(o.get("name") == nom for o in r.json())

    def copier(self, bucket: str, source: str, destination: str) -> None:
        """Copie un fichier dans le stockage (sans le télécharger)."""
        r = self._requete(
            "POST",
            "/storage/v1/object/copy",
            data=json.dumps({"bucketId": bucket, "sourceKey": source, "destinationKey": destination}),
            headers={"Content-Type": "application/json"},
        )
        if r.status_code == 409 or (r.status_code == 400 and "exists" in r.text.lower()):
            return  # déjà copié lors d'un essai précédent
        self._verifier(r, f"Copie de {source}")

    def effacer(self, bucket: str, chemins: list[str]) -> None:
        if not chemins:
            return
        r = self._requete(
            "DELETE",
            f"/storage/v1/object/{bucket}",
            data=json.dumps({"prefixes": chemins}),
            headers={"Content-Type": "application/json"},
        )
        self._verifier(r, "Suppression de fichiers")
