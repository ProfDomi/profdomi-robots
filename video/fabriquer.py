#!/usr/bin/env python3
"""Vidéos des leçons ProfDomi (ordre n° 41) — une vidéo par passage, dans le workflow « Courriels ProfDomi ».

Usage (depuis la racine du dépôt) :
    python -m video.fabriquer --verifier   # efface les vidéos expirées ; code 0 s'il y a une vidéo à fabriquer, 1 sinon
    python -m video.fabriquer              # efface les vidéos expirées, puis fabrique la vidéo suivante

Secrets (variables d'environnement, jamais affichés) : SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY.
Les journaux ne contiennent ni clé, ni adresse signée, ni nom : seulement des nombres.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Protocol

from video.sequence import Etape, sequence

BUCKET_EXPORTS = "exports"
BUCKET_SONS = "lecons-audio"
BUCKET_PORTRAITS = "professeurs"
BUCKET_IMAGES = "lecons-images"  # ordre n° 53 : images et schémas des leçons
MSG_SON = "Un son de la leçon est introuvable : la vidéo n’a pas pu être fabriquée. Réessayez plus tard."
MSG_LECON = "La leçon n’a pas pu être lue : la vidéo n’a pas pu être fabriquée."
MSG_GENERAL = "La vidéo n’a pas pu être fabriquée. Réessayez depuis « Mes vidéos »."


# Ordre n° 88 : les étapes nommées dans le code d'une erreur imprévue (liste fermée : jamais de texte de leçon).
ETAPES = ("chargement", "image", "son", "segment", "assemblage", "envoi")


_FICHIER = re.compile(r"[A-Za-z0-9_]{1,40}\.py")


def _lieu(e: BaseException) -> str | None:
    """Ordre n° 88 bis : « sequence.py:131 », la dernière ligne de la trace dans video/ ou voix/ (hors tests).
    Nom du fichier seul (jamais le chemin) et numéro de ligne : aucun texte de leçon possible."""
    lieu = None
    for f in traceback.extract_tb(e.__traceback__):
        parts = Path(f.filename).parts
        if ("video" in parts or "voix" in parts) and "tests" not in parts:
            nom = Path(f.filename).name
            if _FICHIER.fullmatch(nom) and isinstance(f.lineno, int):
                lieu = f"{nom}:{f.lineno}"
    return lieu


def code_erreur(e: BaseException, etape: str) -> str:
    """« NameError / chargement / sequence.py:131 / nom » : le nom du type d'erreur, l'étape, le fichier et la ligne,
    et pour une NameError le nom manquant (identifiant Python de moins de 40 caractères). Jamais le message de
    l'erreur ni le texte de la leçon."""
    nom = type(e).__name__
    nom = nom if nom.isidentifier() else "Erreur"
    morceaux = [nom, etape if etape in ETAPES else "chargement"]
    lieu = _lieu(e)
    if lieu:
        morceaux.append(lieu)
    if isinstance(e, NameError):
        manquant = getattr(e, "name", None)
        if isinstance(manquant, str) and manquant.isidentifier() and len(manquant) < 40:
            morceaux.append(manquant)
    return " / ".join(morceaux)


class ErreurVideo(RuntimeError):
    """Message court en français, envoyé tel quel à la base (jamais de trace technique ni de clé)."""


class Base(Protocol):
    def rpc(self, nom: str, args: dict[str, Any]) -> Any: ...
    def lire(self, table: str, select: str, filtres: dict[str, str] | None = None) -> list[dict[str, Any]]: ...
    def lire_parmi(self, table: str, select: str, colonne: str, valeurs: list[str]) -> list[dict[str, Any]]: ...
    def telecharger(self, bucket: str, chemin: str) -> bytes: ...
    def televerser(self, bucket: str, chemin: str, contenu: bytes, type_mime: str) -> None: ...
    def effacer(self, bucket: str, chemins: list[str]) -> None: ...
    # Ordre n° 92 : passer une vidéo publicitaire « en_cours ».
    def modifier(self, table: str, ident: str, valeurs: dict[str, Any]) -> Any: ...


class BaseSupabase:
    """Adaptateur du client de voix/ (clé serveur), avec les appels de fonctions de la base."""

    def __init__(self, url: str, cle: str) -> None:
        from voix.mbeta.supabase import Supabase

        self._s = Supabase(url, cle, delai=120.0)

    def rpc(self, nom: str, args: dict[str, Any]) -> Any:
        r = self._s._requete("POST", f"/rest/v1/rpc/{nom}", json=args, headers={"Content-Type": "application/json"})
        self._s._verifier(r, nom)
        return r.json() if r.content else None

    def lire(self, table: str, select: str, filtres: dict[str, str] | None = None) -> list[dict[str, Any]]:
        return self._s.lire(table, select, filtres)

    def lire_parmi(self, table: str, select: str, colonne: str, valeurs: list[str]) -> list[dict[str, Any]]:
        return self._s.lire_parmi(table, select, colonne, valeurs) if valeurs else []

    def telecharger(self, bucket: str, chemin: str) -> bytes:
        return self._s.telecharger(bucket, chemin)

    def televerser(self, bucket: str, chemin: str, contenu: bytes, type_mime: str) -> None:
        self._s.televerser(bucket, chemin, contenu, type_mime)

    def effacer(self, bucket: str, chemins: list[str]) -> None:
        if chemins:
            self._s.effacer(bucket, chemins)

    def modifier(self, table: str, ident: str, valeurs: dict[str, Any]) -> Any:
        return self._s.modifier(table, ident, valeurs)


def _lignes(v: Any) -> list[dict[str, Any]]:
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    return [v] if isinstance(v, dict) else []


def expirer(base: Base) -> int:
    """video_export_expire() puis effacement des fichiers. Renvoie le nombre de vidéos expirées."""
    lignes = _lignes(base.rpc("video_export_expire", {}))
    cles = [k for l in lignes for k in (l.get("storage_keys") or []) if k]
    if cles:
        base.effacer(BUCKET_EXPORTS, cles)
    return len(lignes)


def a_faire(base: Base) -> bool:
    """Y a-t-il une vidéo en attente (ou en préparation, peut-être bloquée) ?"""
    return bool(base.lire("lesson_video_exports", "id", {"status": "in.(en_attente,en_cours)", "limit": "1"}))


def charger(base: Base, version_id: str) -> dict[str, Any]:
    """La version (fiche, plan, phrases, exemples, exercices, sons) et son contexte (matière, classe, professeur)."""
    v = base.lire("lesson_versions", "id,lesson_id,title,objectives,learning_situation,situation_instruction", {"id": f"eq.{version_id}"})
    if not v:
        raise ErreurVideo(MSG_LECON)
    v = v[0]
    l = (base.lire("lessons", "id,number,title,theme_id", {"id": f"eq.{v['lesson_id']}"}) or [{}])[0]
    theme = (base.lire("themes", "id,competency_id", {"id": f"eq.{l.get('theme_id')}"}) or [{}])[0] if l.get("theme_id") else {}
    comp = (base.lire("competencies", "id,subject_id,class_id", {"id": f"eq.{theme.get('competency_id')}"}) or [{}])[0] if theme.get("competency_id") else {}
    matiere = (base.lire("subjects", "id,name", {"id": f"eq.{comp.get('subject_id')}"}) or [{}])[0].get("name") if comp.get("subject_id") else None
    classe = (base.lire("classes", "id,name", {"id": f"eq.{comp.get('class_id')}"}) or [{}])[0].get("name") if comp.get("class_id") else None
    prof = (base.lire("ai_professors", "id,name,portrait_key", {"subject_id": f"eq.{comp.get('subject_id')}", "limit": "1"}) or [{}])[0] if comp.get("subject_id") else {}
    son = "audio_key,audio_text_hash"
    sections = base.lire("lesson_sections", f"id,version_id,parent_id,code,title,level,sort_order,{son}", {"version_id": f"eq.{version_id}"})
    ids = [s["id"] for s in sections]
    return {
        "lesson": {"number": l.get("number"), "title": v.get("title") or l.get("title") or "", "objectives": v.get("objectives"),
                   "learning_situation": v.get("learning_situation"), "situation_instruction": v.get("situation_instruction")},
        "sections": sections,
        "sentences": base.lire_parmi("lesson_sentences", f"id,section_id,sort_order,text,is_essential,{son}", "section_id", ids),
        "examples": base.lire_parmi("lesson_examples", f"id,section_id,sort_order,text,{son}", "section_id", ids),
        "exercises": _exercices(base, version_id, son),
        "figures": _figures(base, ids, son),
        "texts": _textes(base, ids, son),
        "clips": base.lire("lesson_version_clips", f"part,{son}", {"version_id": f"eq.{version_id}"}),
        "matiere": matiere, "classe": classe,
        "professeur": prof.get("name") or "Le professeur", "portrait": prof.get("portrait_key"),
    }


def bandeau(d: dict[str, Any]) -> str:
    n = d["lesson"].get("number")
    return " — ".join(x for x in ["ProfDomi", d.get("matiere"), d.get("classe"), f"Leçon n° {n}" if n is not None else None] if x)


def fabriquer(base: Base, job: dict[str, Any], dossier: Path, outil: str | None = None, journal: Callable[[str], None] = print) -> dict[str, Any]:
    """Fabrique la vidéo d'une demande, envoie ses parties dans `exports`, puis appelle video_export_done.
    Renvoie {keys, duree, taille}. En cas d'erreur, appelle video_export_done avec p_error et relance ErreurVideo."""
    from video import images, montage

    ident = str(job["id"])
    etape = "chargement"
    try:
        d = charger(base, str(job["version_id"]))
        etapes = [e for e in sequence(d) if e.kind != "exam"]
        portrait = None
        if d.get("portrait"):
            try:
                portrait = base.telecharger(BUCKET_PORTRAITS, d["portrait"])
            except Exception:
                portrait = None  # l'initiale à la place
        etape = "image"
        prof = images.medaillon(portrait, d["professeur"])
        etape = "chargement"
        haut = bandeau(d)
        outil = outil or montage.ffmpeg()
        morceaux: list[montage.Morceau] = []
        duree = 0
        for i, e in enumerate(etapes):
            img_path, seg = dossier / f"{i:04d}.png", dossier / f"{i:04d}.mp4"
            son_path: Path | None = None
            if e.kind == "texte":  # ordre n° 98 : « Lisez attentivement le texte. », puis les pages du texte
                for seg_t, d in _segments_texte(base, e, i, dossier, haut, prof, outil):
                    duree += d
                    morceaux.append(montage.Morceau(seg_t, seg_t.stat().st_size, False))
                continue
            if e.kind == "pause":
                texte, longueur = (images.A_TOI if e.reason == "exercise" else "À toi : lis la consigne et réfléchis"), float(montage.PAUSE_S)
            elif e.kind == "end":
                texte, longueur = "Fin de la leçon. Bravo !", float(montage.MINI_S)
            else:
                texte = e.text
                etape = "son"
                if e.key:
                    try:
                        contenu = base.telecharger(BUCKET_SONS, e.key)
                    except Exception as err:
                        raise ErreurVideo(MSG_SON) from err
                    son_path = dossier / f"{i:04d}.son"
                    son_path.write_bytes(contenu)
                    longueur = montage.duree_audio(son_path, outil)
                else:
                    longueur = montage.duree_sans_son(texte)
            etape = "image"
            img_path.write_bytes(images.png(_image_etape(base, e, texte, haut, prof)))
            etape = "segment"
            duree += montage.segment(img_path, son_path, longueur, seg, outil)
            morceaux.append(montage.Morceau(seg, seg.stat().st_size, e.kind == "section"))
            img_path.unlink(missing_ok=True)
            if son_path:
                son_path.unlink(missing_ok=True)
        etape = "assemblage"
        groupes = montage.parties(morceaux)
        cles: list[str] = []
        taille = 0
        for n, groupe in enumerate(groupes, start=1):
            sortie = dossier / f"partie-{n}.mp4"
            etape = "assemblage"
            montage.assembler([m.chemin for m in groupe], sortie, outil)
            contenu = sortie.read_bytes()
            if len(contenu) > montage.PARTIE_MAX:
                raise ErreurVideo("La vidéo est trop lourde pour être enregistrée.")
            etape = "envoi"
            cle = f"{job['requested_by']}/{ident}-{n}.mp4"
            base.televerser(BUCKET_EXPORTS, cle, contenu, "video/mp4")
            cles.append(cle)
            taille += len(contenu)
        etape = "envoi"
        base.rpc("video_export_done", {"p_id": ident, "p_keys": cles, "p_duration": duree, "p_size": taille, "p_error": None})
        journal(f"Vidéo prête : {len(etapes)} étapes, {len(cles)} partie(s), {duree} s, {taille // 1024} Ko.")
        return {"keys": cles, "duree": duree, "taille": taille}
    except ErreurVideo as e:
        _echec(base, ident, str(e), journal)
        raise
    except Exception as e:  # erreur imprévue : message général, jamais la trace
        # Ordre n° 88 : une ligne technique (type d'erreur et étape), jamais le message ni le texte de la leçon.
        code = code_erreur(e, etape)
        journal(f"Erreur technique : {code}.")
        msg = (str(e) if isinstance(e, montage.ErreurMontage) else MSG_GENERAL) + f" (code : {code})"
        _echec(base, ident, msg, journal)
        raise ErreurVideo(msg) from None


def _segments_texte(base: Base, e: Etape, i: int, dossier: Path, haut: str, prof: Any, outil: str) -> list[tuple[Path, int]]:
    """Ordre n° 98 : un texte d'étude. D'abord « Lisez attentivement le texte. » au tableau, puis le texte en pages
    lisibles avec ses numéros de ligne ; avec la lecture du professeur, chaque page porte sa part du son (synchronisée),
    sans lecture, environ 15 s par bloc de 10 lignes. Renvoie [(morceau vidéo, durée)]. Journaux : rien du texte."""
    from video import images, montage, textes

    t = e.meta.get("texte") or {}
    son_path: Path | None = None
    duree_son: float | None = None
    if e.key:
        try:
            contenu = base.telecharger(BUCKET_SONS, e.key)
        except Exception as err:
            raise ErreurVideo(MSG_SON) from err
        son_path = dossier / f"{i:04d}.son"
        son_path.write_bytes(contenu)
        duree_son = montage.duree_audio(son_path, outil)
    out: list[tuple[Path, int]] = []
    intro_img, intro = dossier / f"{i:04d}-0.png", dossier / f"{i:04d}-0.mp4"
    intro_img.write_bytes(images.png(images.image(e.text, haut, prof)))
    out.append((intro, montage.segment(intro_img, None, montage.MINI_S, intro, outil)))
    intro_img.unlink(missing_ok=True)
    pages = textes.pages_du_texte(t, duree_son)
    for k, p in enumerate(pages, start=1):
        img, seg = dossier / f"{i:04d}-{k}.png", dossier / f"{i:04d}-{k}.mp4"
        img.write_bytes(images.png(textes.image_page(t, p, k, len(pages), haut, son_path is not None)))
        out.append((seg, montage.segment(img, son_path, p.duree, seg, outil, debut=p.debut)))
        img.unlink(missing_ok=True)
    if son_path:
        son_path.unlink(missing_ok=True)
    return out


def _image_etape(base: Base, e: Any, texte: str, haut: str, prof: Any) -> Any:
    """L'image d'une étape ; ordre n° 53 : une image de la leçon occupe l'écran (repli : sa description écrite)."""
    from video import images

    if e.kind == "trace":
        from video import traces

        try:  # ordre n° 54 : le tracé jusqu'à cette étape (repli : la phrase écrite)
            return traces.image(e.meta["spec"], int(e.meta["etape"]), texte, e.meta.get("caption"))
        except Exception:  # noqa: BLE001
            pass
    if e.kind == "figure" and e.meta.get("image_key"):
        try:
            return images.figure(base.telecharger(BUCKET_IMAGES, e.meta["image_key"]), e.meta.get("caption"), e.meta.get("source"))
        except Exception:  # image absente ou illisible : la description reste à l'écran
            pass
    return images.image(texte, haut, prof, titre=e.kind in ("sheet", "section") and e.part in (None, "titre"), essentiel=e.essential)


def _figures(base: Base, ids: list[str], son: str) -> list[dict]:
    """Ordre n° 53 (base n° 43) : les images des parties ; table absente : aucune."""
    if not ids:
        return []
    try:
        return base.lire_parmi("lesson_figures", f"id,section_id,sort_order,kind,spec,step_audio,image_key,width,height,caption,spoken_text,source,{son}", "section_id", ids)
    except Exception:
        return []


def _textes(base: Base, ids: list[str], son: str) -> list[dict]:
    """Ordre n° 98 (base n° 79) : les textes d'étude des parties ; table absente : aucun."""
    if not ids:
        return []
    try:
        return base.lire_parmi("lesson_texts", f"id,section_id,sort_order,title,author,work,text_date,text,lang,read_aloud,line_numbers,{son}", "section_id", ids)
    except Exception:
        return []


def _exercices(base: Base, version_id: str, son: str) -> list[dict]:
    """Ordre n° 49 : + audio_only (compréhension orale) si la colonne existe (base n° 39).
    Ordre n° 88 bis : définie AVANT « if __name__ == '__main__' », sinon `python -m video.fabriquer` (le workflow)
    appelle charger() avant qu'elle existe : NameError à chaque vidéo."""
    try:
        return base.lire("exercises", f"id,version_id,after_section_id,type,statement,audio_only,sort_order,{son}", {"version_id": f"eq.{version_id}"})
    except Exception:  # noqa: BLE001
        return base.lire("exercises", f"id,version_id,after_section_id,type,statement,sort_order,{son}", {"version_id": f"eq.{version_id}"})


def _echec(base: Base, ident: str, message: str, journal: Callable[[str], None]) -> None:
    try:
        base.rpc("video_export_done", {"p_id": ident, "p_keys": [], "p_duration": None, "p_size": None, "p_error": message})
    except Exception:
        journal("Impossible d’enregistrer l’échec dans la base (nouvel essai au prochain passage).")
    journal("Vidéo en échec.")


def executer(base: Base, verifier: bool = False, journal: Callable[[str], None] = print) -> int:
    """0 : rien à faire ou vidéo faite ; en mode --verifier : 0 s'il y a du travail, 1 sinon."""
    expirees = expirer(base)
    if expirees:
        journal(f"Vidéos expirées effacées : {expirees}.")
    from video import publicite

    if verifier:
        # Ordre n° 92 : une vidéo de leçon OU une vidéo publicitaire prête (sons de M. Beta à jour).
        travail = a_faire(base) or publicite.a_faire(base)
        journal("Une vidéo est à fabriquer." if travail else "Rien à fabriquer.")
        return 0 if travail else 1
    job = _lignes(base.rpc("video_export_next", {}))
    if not job or not job[0].get("id"):
        journal("Aucune vidéo de leçon à fabriquer.")
    else:
        debut = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="video-") as tmp:
            try:
                fabriquer(base, job[0], Path(tmp), journal=journal)
            except ErreurVideo:
                pass  # l'échec est enregistré : l'étape ne doit pas faire échouer le workflow
        journal(f"Durée de fabrication : {time.monotonic() - debut:.0f} s.")
    # Ordre n° 92 : puis une vidéo publicitaire par passage (en_attente → en_cours → promo_video_done).
    with tempfile.TemporaryDirectory(prefix="publicite-") as tmp:
        if not publicite.executer(base, Path(tmp), journal=journal):
            journal("Aucune vidéo publicitaire à fabriquer.")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    url, cle = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not cle:
        print("Secrets SUPABASE_URL ou SUPABASE_SERVICE_ROLE_KEY absents : rien à faire.")
        return 1 if "--verifier" in argv else 0
    return executer(BaseSupabase(url, cle), verifier="--verifier" in argv)


if __name__ == "__main__":
    raise SystemExit(main())
