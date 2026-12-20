#!/usr/bin/env python3
"""Voix des professeurs virtuels — fabrique les sons des phrases et exemples des leçons.

Chaque professeur (un par matière, mise à jour de la base n° 15) lit ses phrases et les leçons de sa matière
avec sa voix de référence (voix-reference/<voice_reference_key>, jamais dans Git). Un professeur sans voix
utilise la voix de M. Beta en attendant la sienne (ordre n° 36), et c'est signalé dans le compte rendu.

Usage :
  python voix/generer.py                 génère ce qui manque (leçons envoyées, approuvées, publiées)
  python voix/generer.py --verifier      vérification rapide : y a-t-il quelque chose à générer ?
  python voix/generer.py --simulation    liste ce qui serait généré, sans rien produire
  python voix/generer.py --essai "Texte" fabrique un seul fichier local, sans rien écrire dans Supabase
  python voix/generer.py --mesure        mesure la vitesse avec la voix intégrée du modèle (sans Supabase)
  python voix/generer.py --controle      réécoute les sons déjà fabriqués et liste les douteux (ordre n° 47)
  python voix/generer.py --controle --refaire-douteux   … puis refait directement les douteux

La clé secrète est lue dans les variables d'environnement SUPABASE_URL et
SUPABASE_SERVICE_ROLE_KEY (secrets GitHub). Elle n'est jamais affichée.
"""
from __future__ import annotations

import argparse
import os
from dataclasses import replace
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mbeta.rapport import Bilan, duree_lisible, icone_absent, noter_sons, publier, sortie_github  # noqa: E402
from mbeta.budget import (  # noqa: E402
    CHEMIN_PROGRES_STOCKAGE, MSG_BUDGET, MSG_CONTROLE, SEAU_PROGRES, activer_miroir, duree_passage, ecrire_progres, lire_a_refaire, lire_budget,
    lire_progres, miroir_echecs, restaurer_progres,
)
from mbeta.bruit import RAISON_BRUIT, fin_de_parole_sure, passages_bruyants, reglages_bruit  # noqa: E402
from mbeta.selection import (  # noqa: E402
    ANCIENNES_TABLES,
    BUCKET_REFERENCE,
    BUCKET_SONS,
    TABLES_A_PART,
    elements_promo,
    FICHIER_REFERENCE,
    STATUTS_A_TRAITER,
    NOMS_GENRES,
    TABLES,
    Element,
    elements_etapes,
    etapes_du_trace,
    sons_des_etapes,
    elements_a_generer,
    elements_exercices,
    elements_fiche,
    elements_mbeta,
    elements_parties,
    elements_textes,
    au_nom_de,
    fiche_de_version,
    matieres_des_lecons,
    message_voix_de_secours,
    voix_de_secours,
    par_voix,
    professeurs,
    reglages_du_professeur,
    Professeur,
    preparer,
    texte_lu,
    trier,
    index_des_sons,
    meme_lecon,
    repartir,
)
from mbeta.ecoute import RAISON, apercu, juger, langue_de_matiere, reglages_ecoute  # noqa: E402
from mbeta.langues import langue_valide  # noqa: E402
from mbeta.signalements import ids_signales, marquer_refaits, refaits_a_marquer  # noqa: E402
from mbeta.supabase import ErreurSupabase, Supabase  # noqa: E402
from mbeta.texte import charger_regles, charger_reglages, normaliser, parole_prevue_s  # noqa: E402
from mbeta.textes_lus import textes_fiche  # noqa: E402
from mbeta.textes_etude import COLONNES as COLONNES_TEXTES, SANS_EXTRAIT, TABLE as TABLE_TEXTES, preparer_texte  # noqa: E402

DOSSIER = Path(__file__).resolve().parent
# Tables qui peuvent manquer si la mise à jour de la base correspondante n'est pas encore faite.
TABLES_OPTIONNELLES = ("mbeta_phrases", "lesson_figures", "lesson_texts")  # n° 53 : lesson_figures (base n° 43) ; n° 98 : lesson_texts (base n° 79)
# Statut et fiche de chaque version (mise à jour n° 6 : la fiche est rangée dans la version).
COLONNES_VERSION = "id,lesson_id,status,title,objectives,learning_situation,situation_instruction"
MSG_SECRETS = (
    "❌ Les secrets GitHub **SUPABASE_URL** et **SUPABASE_SERVICE_ROLE_KEY** ne sont pas configurés.\n\n"
    "Dans GitHub : Settings > Secrets and variables > Actions > New repository secret (voir le README, étape 3)."
)
TITRE = "Voix des professeurs virtuels"


def msg_reference(nom: str, voix: str) -> str:
    """Voix de référence absente du stockage."""
    return (
        f"❌ La voix de référence de **{nom}** est introuvable : déposez **{voix}** dans "
        "Supabase > Storage > **voix-reference** (ou depuis l'onglet « Professeurs virtuels » de l'administration ; voir le README)."
    )


def voix_absentes(sb: Supabase, elements: list[Element]) -> dict[str, str]:
    """Voix de référence nécessaires mais absentes du stockage : fichier → nom du professeur."""
    out: dict[str, str] = {}
    for voix, groupe in par_voix(elements):
        if not sb.existe(BUCKET_REFERENCE, voix):
            out[voix] = groupe[0].nom_professeur
    return out
PHRASES_MESURE = [
    "Bonjour à tous. Aujourd'hui, nous allons apprendre à construire une dissertation philosophique.",
    "Toute dissertation commence par une introduction qui pose le problème.",
    "Lisez le sujet plusieurs fois, et soulignez les mots importants.",
    "La liberté est-elle une illusion ? Voilà une question que les philosophes se posent depuis longtemps.",
    "Premièrement, on définit les termes. Deuxièmement, on cherche le problème. Troisièmement, on construit le plan.",
]


def connexion() -> Supabase:
    url = os.environ.get("SUPABASE_URL", "").strip()
    cle = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not cle:
        publier(MSG_SECRETS)
        sys.exit(1)
    return Supabase(url, cle)


def lire_professeurs(sb: Supabase) -> list[Professeur] | None:
    """Les professeurs virtuels (mise à jour n° 15). None : table absente, ancien fonctionnement (M. Beta seul)."""
    try:
        return professeurs(sb.lire("ai_professors", "id,name,subject_id,voice_reference_key,active"))
    except Exception:  # noqa: BLE001
        return None


def elements_lecons(sb: Supabase, versions: list[dict], regles, reglages, forcer: frozenset[str], langue: str = "fr") -> list[Element]:
    """Fiche, titres de parties, phrases, exemples et énoncés d'exercices des versions données."""
    if not versions:
        return []
    ids_versions = [v["id"] for v in versions]
    ids_lecons = sorted({v["lesson_id"] for v in versions})
    sections = sb.lire_parmi(
        "lesson_sections", colonnes_lang(sb, "lesson_sections", "id,version_id,parent_id,code,title,spoken_title,level,sort_order,audio_key,audio_text_hash"), "version_id", ids_versions
    )
    exercices = sb.lire_parmi(
        "exercises", colonnes_lang(sb, "exercises", "id,version_id,type,statement,spoken_statement,sort_order,audio_key,audio_text_hash"), "version_id", ids_versions
    )
    lecons = sb.lire_parmi("lessons", "id,number", "id", ids_lecons)  # seulement le numéro : la fiche est dans la version
    clips = sb.lire_parmi(TABLES["fiche"], "version_id,part,audio_key,audio_text_hash", "version_id", ids_versions)
    ids = [s["id"] for s in sections]
    colonnes = colonnes_lang(sb, TABLES["phrase"], "id,section_id,sort_order,text,spoken_text,audio_key,audio_text_hash")
    phrases = sb.lire_parmi(TABLES["phrase"], colonnes, "section_id", ids) if ids else []
    exemples = sb.lire_parmi(TABLES["exemple"], colonnes, "section_id", ids) if ids else []
    figures = lire_figures(sb, ids)
    textes = lire_textes(sb, ids)
    return (
        elements_fiche(versions, lecons, clips, regles, reglages, forcer)
        + elements_parties(versions, sections, regles, reglages, forcer, langue)
        + elements_a_generer(versions, sections, phrases, exemples, regles, reglages, forcer, langue, figures)
        + elements_etapes(versions, sections, figures, regles, reglages, forcer, langue)
        + elements_exercices(versions, exercices, regles, reglages, forcer, langue)
        + elements_textes(versions, sections, textes, regles, reglages, forcer, langue)
    )


# Ordre n° 54 (base n° 44) : genre, tracé et sons des étapes.
COLONNES_FIGURES = "id,section_id,sort_order,kind,spec,step_audio,caption,spoken_text,lang,audio_key,audio_text_hash"


def lire_figures(sb: Supabase, ids_sections: list[str]) -> list[dict]:
    """Ordre n° 53 (base n° 43) : les images des parties (table lesson_figures). Table absente : aucune image."""
    if not ids_sections:
        return []
    try:
        return sb.lire_parmi(TABLES["figure"], COLONNES_FIGURES, "section_id", ids_sections)
    except Exception:  # noqa: BLE001  (base pas encore à jour : on continue sans les images)
        return []


def lire_textes(sb: Supabase, ids_sections: list[str]) -> list[dict]:
    """Ordre n° 98 (base n° 79) : les textes d'étude des parties (table lesson_texts). Table absente : aucun texte."""
    if not ids_sections:
        return []
    try:
        return sb.lire_parmi(TABLE_TEXTES, COLONNES_TEXTES, "section_id", ids_sections)
    except Exception:  # noqa: BLE001  (base pas encore à jour : on continue sans les textes)
        return []


_AVEC_LANG: dict[str, bool] = {}


def colonnes_lang(sb: Supabase, table: str, colonnes: str) -> str:
    """Ordre n° 49 (base n° 39) : + la colonne `lang` si elle existe (sinon : la langue de la matière, comme avant)."""
    if table not in _AVEC_LANG:
        try:
            sb.lire(table, "lang", {"id": "is.null"})  # aucune ligne : vérifie seulement que la colonne existe
            _AVEC_LANG[table] = True
        except Exception:  # noqa: BLE001
            _AVEC_LANG[table] = False
    return f"{colonnes},lang" if _AVEC_LANG[table] else colonnes


def langues_des_matieres(sb: Supabase) -> dict[str, str]:
    """Ordre n° 49 : subjects.lang ; le nom de la matière seulement en secours (colonne absente ou vide)."""
    try:
        lignes = sb.lire("subjects", "id,name,lang")
    except Exception:  # noqa: BLE001
        try:
            lignes = sb.lire("subjects", "id,name")
        except Exception:  # noqa: BLE001
            return {}
    return {str(s["id"]): langue_valide(s.get("lang"), langue_de_matiere(str(s.get("name") or ""))) for s in lignes}


def collecter(sb: Supabase, regles, reglages, forcer: frozenset[str] = frozenset(), absents: list[str] | None = None) -> list[Element]:
    """Tout ce que les professeurs doivent lire. `absents` reçoit les messages « Mme Zêta : pas encore de voix »."""
    absents = absents if absents is not None else []
    profs = lire_professeurs(sb)
    versions = sb.lire("lesson_versions", COLONNES_VERSION, {"status": f"in.({','.join(STATUTS_A_TRAITER)})"})
    if profs is None:
        # Ancien fonctionnement : M. Beta lit toutes les phrases et toutes les leçons (voix m-beta.wav).
        try:
            phrases_mbeta = sb.lire(TABLES["mbeta"], colonnes_lang(sb, TABLES["mbeta"], "id,text,sort_order,audio_key,audio_text_hash"))
        except Exception:  # noqa: BLE001
            phrases_mbeta = []
        promo = elements_publicite(sb, regles, reglages, FICHIER_REFERENCE, forcer)
        return trier(promo + elements_mbeta(phrases_mbeta, regles, reglages, forcer) + elements_lecons(sb, versions, regles, reglages, forcer))

    try:
        phrases_mbeta = sb.lire(TABLES["mbeta"], colonnes_lang(sb, TABLES["mbeta"], "id,professor_id,text,sort_order,audio_key,audio_text_hash"))
    except Exception:  # noqa: BLE001
        phrases_mbeta = []
    # Matière de chaque leçon : leçon → thème → compétence → matière.
    ids_lecons = sorted({v["lesson_id"] for v in versions})
    lecons = sb.lire_parmi("lessons", "id,theme_id", "id", ids_lecons) if ids_lecons else []
    ids_themes = sorted({str(l["theme_id"]) for l in lecons if l.get("theme_id")})
    themes = sb.lire_parmi("themes", "id,competency_id", "id", ids_themes) if ids_themes else []
    ids_comp = sorted({str(t["competency_id"]) for t in themes if t.get("competency_id")})
    competences = sb.lire_parmi("competencies", "id,subject_id", "id", ids_comp) if ids_comp else []
    matiere = matieres_des_lecons(lecons, themes, competences)

    # Ordre n° 49 : langue de chaque matière (subjects.lang), pour la voix et pour l'écoute.
    langues = langues_des_matieres(sb)
    out: list[Element] = []
    servies: set[str] = set()
    secours = voix_de_secours(profs)
    avec_secours: list[str] = []
    for prof in (p for p in profs if p.actif):
        mes_phrases = [p for p in phrases_mbeta if p.get("professor_id") == prof.id]
        mes_versions = [v for v in versions if prof.matiere and matiere.get(str(v["lesson_id"])) == prof.matiere]
        servies.update(str(v["lesson_id"]) for v in mes_versions)
        # Ordre n° 36 : pas encore de voix propre → la voix de M. Beta, en attendant (signalé dans le compte rendu).
        voix = prof.voix or secours
        if not prof.voix:
            avec_secours.append(prof.nom)
        rp = reglages_du_professeur(reglages, voix)
        langue = langues.get(str(prof.matiere or ""), "fr")
        # Les phrases du professeur sont lues dans leur propre langue (mbeta_phrases.lang) ; les leçons, dans celle de la matière.
        out += au_nom_de(elements_mbeta(mes_phrases, regles, rp, forcer) + elements_lecons(sb, mes_versions, regles, rp, forcer, langue), prof, voix)
    if avec_secours:
        absents.append(message_voix_de_secours(avec_secours))
    # Ordre n° 92 : les scènes publicitaires lues par M. Beta (voix de secours = la sienne), prioritaires.
    out += elements_publicite(sb, regles, reglages, secours, forcer)
    orphelines = sorted({str(v["lesson_id"]) for v in versions} - servies)
    if orphelines:
        absents.append(f"{len(orphelines)} leçon(s) dont la matière n'a pas de professeur virtuel actif : sautée(s)")
    return trier(out)


def elements_publicite(sb: Supabase, regles, reglages, voix: str, forcer: frozenset[str] = frozenset()) -> list[Element]:
    """Ordre n° 92 (base n° 76) : les scènes `voice = 'mbeta'` des vidéos publicitaires `en_attente`, avec la voix de M. Beta.
    Tables absentes (base pas encore à jour) : rien."""
    try:
        videos = sb.lire("promo_videos", "id,status", {"status": "eq.en_attente"})
        ids = sorted({str(v["id"]) for v in videos})
        scenes = sb.lire_parmi("promo_scenes", "id,video_id,sort_order,voice,spoken_text,audio_key,audio_text_hash", "video_id", ids) if ids else []
    except Exception:  # noqa: BLE001
        return []
    rp = reglages_du_professeur(reglages, voix)
    return [replace(e, voix=voix, nom_professeur="M. Beta") for e in elements_promo(videos, scenes, regles, rp, forcer)]


def lire_index(sb: Supabase) -> dict[str, list[str]]:
    """Tous les sons déjà fabriqués (toutes tables, toutes versions, toutes leçons), par empreinte."""
    lignes: list[dict] = []
    filtre = {"audio_key": "not.is.null", "audio_text_hash": "not.is.null"}
    for table in dict.fromkeys(TABLES.values()):
        if table in TABLES_OPTIONNELLES or table in TABLES_A_PART:
            continue
        lignes += sb.lire(table, "audio_key,audio_text_hash", filtre)
    for table in (*TABLES_OPTIONNELLES, *ANCIENNES_TABLES):  # ignorées si elles n'existent pas
        try:
            lignes += sb.lire(table, "audio_key,audio_text_hash", filtre)
        except Exception:  # noqa: BLE001
            pass
    return index_des_sons(lignes)


def utilise_ailleurs(sb: Supabase, cle: str) -> bool:
    """Un fichier est-il encore utilisé par une ligne (y compris dans l'ancienne table des sons de fiche) ?"""
    if any(sb.utilise(t, cle) for t in dict.fromkeys(TABLES.values()) if t not in TABLES_OPTIONNELLES and t not in TABLES_A_PART):
        return True
    for table in (*TABLES_OPTIONNELLES, *ANCIENNES_TABLES):
        try:
            if sb.utilise(table, cle):
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def texte_actuel(sb: Supabase, el: Element, ligne: dict, regles) -> str:
    """Texte prononcé d'après la base au moment de l'enregistrement du son."""
    if el.genre == "fiche":
        versions = sb.lire("lesson_versions", COLONNES_VERSION, {"id": f"eq.{el.version_id}"})
        lecons = sb.lire("lessons", "id,number", {"id": f"eq.{el.lesson_id}"})
        if not versions:
            return ""
        fiche = fiche_de_version(versions[0], lecons[0].get("number") if lecons else None)
        return normaliser(textes_fiche(fiche).get(str(el.partie_fiche), ""), regles)
    if el.genre == "texte":  # ordre n° 98 : paragraphes, sans numéros de ligne
        prep_t = preparer_texte(ligne, el.langue, regles, {})
        return prep_t[0] if prep_t else ""
    prep = preparer(texte_lu(el.genre, ligne, el.langue), el.langue, regles, {})
    return prep[0] if prep else ""


def appliquer_etape(sb: Supabase, el: Element, cle: str, regles) -> bool:
    """Ordre n° 54 : range le son d'une étape dans lesson_figures.step_audio[rang] = {hash, key}."""
    lignes = sb.lire(el.table, "id,spec,step_audio", {"id": f"eq.{el.id}"})
    if not lignes:
        return False
    ligne = lignes[0]
    dits = etapes_du_trace(ligne)
    i = int(el.etape or 0)
    if i >= len(dits):
        return False  # étape retirée pendant le traitement
    sons = [{"hash": x.get("hash"), "key": x.get("key")} for x in sons_des_etapes(ligne)][: len(dits)]
    sons += [{"hash": None, "key": None} for _ in range(len(dits) - len(sons))]
    ancien = sons[i].get("key")
    prep = preparer(dits[i], el.langue, regles, {})
    # Texte modifié entre-temps : le son est rangé sans empreinte, il sera refait au prochain passage.
    sons[i] = {"hash": el.empreinte if prep and prep[0] == el.texte_normalise else None, "key": cle}
    sb.modifier(el.table, el.id, {"step_audio": sons})
    if ancien and ancien != cle and all(x.get("key") != ancien for x in sons) and not utilise_ailleurs(sb, ancien):
        sb.effacer(BUCKET_SONS, [ancien])
    return True


def appliquer(sb: Supabase, el: Element, cle: str, regles) -> bool:
    """Enregistre le son `cle` pour l'élément. Renvoie False si la ligne a disparu."""
    if el.genre == "etape":
        return appliquer_etape(sb, el, cle, regles)
    valeurs = {"audio_key": cle, "audio_text_hash": el.empreinte}
    if el.genre == "fiche":
        lignes = sb.inserer_ou_modifier(el.table, {"version_id": el.version_id, "part": el.partie_fiche, **valeurs}, "version_id,part")
    else:
        lignes = sb.modifier(el.table, el.id, valeurs)
    if not lignes:  # supprimée pendant le traitement
        return False
    # Texte modifié entre-temps : on invalide pour refaire au prochain passage.
    if texte_actuel(sb, el, lignes[0], regles) != el.texte_normalise:
        if el.genre == "fiche":
            sb.inserer_ou_modifier(el.table, {"version_id": el.version_id, "part": el.partie_fiche, "audio_text_hash": None}, "version_id,part")
        else:
            sb.modifier(el.table, el.id, {"audio_text_hash": None})
    # Ancien fichier plus utilisé par personne (dans aucune table) : on l'efface.
    ancien = el.ancien_audio_key
    if el.genre == "promo":  # ordre n° 92 : toujours sons/<scène>.mp3 (remplacé) ; un autre ancien fichier de la scène est effacé
        if ancien and ancien != cle:
            sb.effacer(el.bucket, [ancien])
        return True
    if ancien and ancien != cle and not utilise_ailleurs(sb, ancien):
        sb.effacer(BUCKET_SONS, [ancien])
    return True


def reutiliser(sb: Supabase, el: Element, source: str, regles) -> None:
    """Donne à l'élément un son déjà fabriqué avec la même empreinte, sans calcul."""
    if meme_lecon(el, source):
        cle = source
    else:  # autre leçon : copie sous le chemin de cette leçon (droits de lecture)
        sb.copier(BUCKET_SONS, source, el.chemin)
        cle = el.chemin
    if not appliquer(sb, el, cle, regles) and cle == el.chemin and cle != source:
        sb.effacer(BUCKET_SONS, [cle])


def passe_reutilisation(sb: Supabase, elements: list[Element], regles, bilan: Bilan, forcer: frozenset[str]) -> list[Element]:
    """Réutilise tout ce qui peut l'être ; renvoie ce qu'il reste à fabriquer."""
    index = lire_index(sb)
    deja_vus: dict[str, bool] = {}

    def existe(cle: str) -> bool:
        if cle not in deja_vus:
            deja_vus[cle] = sb.existe(BUCKET_SONS, cle)
        return deja_vus[cle]

    # Ordre n° 92 : une scène publicitaire est toujours fabriquée (autre seau : pas de copie depuis les leçons).
    candidats = [e for e in elements if e.id not in forcer and e.genre != "promo"]
    reutilisables, a_fabriquer = repartir(candidats, index, existe)
    a_fabriquer = [e for e in elements if e.id not in forcer and e.genre == "promo"] + a_fabriquer
    for el, source in reutilisables:
        try:
            reutiliser(sb, el, source, regles)
            bilan.reutilises += 1
            bilan.compter(el.genre)
        except Exception as e:  # noqa: BLE001
            a_fabriquer.append(el)
            print(f"Réutilisation impossible pour {el.genre} {el.id} : {type(e).__name__}", flush=True)
    return a_fabriquer + [e for e in elements if e.id in forcer]


def verifier(simulation: bool, forcer: frozenset[str] = frozenset()) -> int:
    """Étape légère : secrets, réutilisation sans calcul, voix de référence, éléments à générer."""
    sb = connexion()
    bilan = Bilan()
    absents: list[str] = []
    forcer = forcer | ids_signales(sb)  # ordre n° 47 : les sons signalés depuis la classe sont à refaire
    try:
        regles = charger_regles()
        elements = collecter(sb, regles, charger_reglages(), forcer, absents)
        if elements and not simulation:
            # Les sons identiques déjà fabriqués sont réutilisés ici, sans installer le modèle.
            elements = passe_reutilisation(sb, elements, regles, bilan, forcer)
        manquantes = voix_absentes(sb, elements)
    except ErreurSupabase as e:
        publier(f"❌ {e}\n\nVérifiez l'adresse et la clé secrète dans les secrets GitHub, et que la mise à jour de la base n° 3 a été faite.")
        return 1
    # Ordre n° 55 : budget de minutes atteint → pas de fabrication ce mois-ci (le gros job ne démarre pas).
    budget = None if simulation else lire_budget(sb)
    if budget and budget.atteint and elements:
        sortie_github("a_faire", "false")
        publier(f"## {TITRE}\n\n⏸️ {MSG_BUDGET}\n\n{budget.texte()} · {len(elements)} élément(s) en attente.\n")
        return 0
    for voix, nom in manquantes.items():
        publier(msg_reference(nom, voix))
    elements = [e for e in elements if e.voix not in manquantes]
    sortie_github("a_faire", "true" if elements and not simulation else "false")
    sortie_github("nombre", str(len(elements)))
    reutil = f"\n\nSons réutilisés sans calcul : **{bilan.reutilises}**." if bilan.reutilises else ""
    sans_voix = ("\n\n" + "\n".join(f"- {icone_absent(a)} {a}" for a in absents)) if absents else ""
    if not elements:
        if manquantes:
            return 1
        publier(f"## {TITRE}\n\n✅ Rien à générer : tous les sons sont à jour.{reutil}{sans_voix}\n")
        return 0
    par_statut = {s: sum(1 for e in elements if e.statut == s) for s in STATUTS_A_TRAITER}
    texte = [
        f"## {TITRE}" + (" — simulation" if simulation else ""),
        "",
        f"**{len(elements)}** élément(s) à générer : {par_statut['publie']} dans des leçons publiées, "
        f"{par_statut['approuve']} approuvées, {par_statut['soumis']} envoyées à l'inspecteur.{reutil}",
        "",
        "Par type : " + ", ".join(f"{NOMS_GENRES[g]} {sum(1 for e in elements if e.genre == g)}" for g in NOMS_GENRES),
        "",
        "Par professeur : " + ", ".join(f"{g[0].nom_professeur} {len(g)}" for _, g in par_voix(elements)),
    ]
    if sans_voix:
        texte.append(sans_voix)
    if simulation:
        texte += ["", "| Statut | Professeur | Type | Texte |", "|---|---|---|---|"]
        for e in elements[:100]:
            extrait = SANS_EXTRAIT if e.genre == "texte" else apercu(e.texte_normalise, 80).replace("|", "/")
            texte.append(f"| {e.statut} | {e.nom_professeur} | {e.genre} | {extrait} |")
        if len(elements) > 100:
            texte.append(f"| … | | | et {len(elements) - 100} autres |")
        texte += ["", "Mode simulation : rien n'a été produit."]
    publier("\n".join(texte) + "\n")
    return 0


def ligne_douteuse(el: Element, raisons, entendu: str = "") -> str:
    """Une ligne de la section « douteux » : identifiant, raison, texte et ce que l'écoute a entendu (60 caractères au plus)."""
    raison = " ; ".join(raisons) if raisons else "fin de phrase peut-être coupée"
    if el.genre == "texte":  # ordre n° 98 : aucun texte d'étude dans les journaux (dépôt public)
        return f"{el.genre} `{el.id}` ({el.statut}) — {raison} : {SANS_EXTRAIT}"
    ligne = f"{el.genre} `{el.id}` ({el.statut}) — {raison} : « {apercu(el.texte_normalise)} »"
    return ligne + (f" — entendu : « {apercu(entendu)} »" if entendu else "")


def traiter(sb: Supabase, synth, el: Element, regles, reglages, dossier: Path, bilan: Bilan) -> bool:
    """Fabrique, téléverse et enregistre le son. Renvoie True s'il n'est pas douteux (écoute comprise)."""
    from mbeta.synthese import en_mp3

    debut = time.monotonic()
    ecoute_avant = getattr(getattr(synth, "ecouteur", None), "temps_s", 0.0)
    # Ordre n° 98 : un texte d'étude, paragraphe par paragraphe (0,6 s de pause entre deux paragraphes).
    res = synth.generer_morceaux(el.morceaux_lus, el.pauses) if el.pauses else synth.generer_morceaux(el.morceaux_lus)
    bilan.calcul_s += time.monotonic() - debut
    if getattr(synth, "ecouteur", None) is not None:
        bilan.ecoute_s += synth.ecouteur.temps_s - ecoute_avant
        bilan.ecoutes += 1
    bilan.son_s += len(res.son) / synth.sr
    if res.repris:
        bilan.reprises += 1
    # Ordre n° 94 : bruits coupés sans refaire, longs textes découpés, synthèses faites, gardés après 3 essais.
    bilan.bruits_coupes += int(getattr(res, "coupes", 0) or 0)
    reprise = dict(reglages.get("reprise", {}) or {})
    if parole_prevue_s(el.texte_normalise, float(reprise.get("caracteres_par_seconde_cible", 16))) > float(reprise.get("decoupage_long_s", 25)):
        bilan.textes_decoupes += 1
    bilan.essais += int(getattr(res, "essais", 0) or 0)
    if res.douteux and any(str(r).startswith("à écouter") for r in res.raisons):
        bilan.a_ecouter += 1
    if res.douteux:
        bilan.douteux.append(ligne_douteuse(el, res.raisons, res.entendu if RAISON in res.raisons else ""))
    mp3 = en_mp3(res.son, synth.sr, dossier / f"{el.id}{'' if el.etape is None else f'-{el.etape}'}.mp3", int(reglages["mp3_kbps"]), int(reglages["frequence_hz"]))
    sb.televerser(el.bucket, el.chemin, mp3)
    if not appliquer(sb, el, el.chemin, regles):
        sb.effacer(el.bucket, [el.chemin])
        return False
    return not res.douteux


def creer_ecouteur(reglages, bilan: Bilan):
    """L'écoute (faster-whisper), si elle est active. Indisponible : on continue sans, et c'est dit dans le compte rendu."""
    re_ = reglages_ecoute(reglages)
    if not re_["ecoute_active"]:
        return None
    try:
        from mbeta.ecoute import Ecouteur

        e = Ecouteur(str(re_["ecoute_modele"]))
        bilan.ecoute_modele = e.modele_nom
        bilan.ecoute_chargement_s = e.chargement_s
        return e
    except Exception as ex:  # noqa: BLE001
        bilan.sans_voix.append(f"écoute indisponible ({type(ex).__name__}) : sons vérifiés seulement sur la durée")
        return None


def tous_reussis(reussis: list[str], etapes_attendues: dict[str, int]) -> list[str]:
    """Les identifiants réussis ; un tracé seulement si toutes ses étapes à refaire ont réussi (ordre n° 54)."""
    out = []
    for i in reussis:
        if i in etapes_attendues and reussis.count(i) < etapes_attendues[i]:
            continue
        out.append(i)
    return out


def generer(limite_heures: float, forcer: frozenset[str] = frozenset(), essayes: set[str] | None = None, apres_son=None) -> int:
    """Fabrique les sons manquants (et `forcer`). Ordre n° 90 : `essayes` reçoit les identifiants refaits dans ce passage.
    Ordre n° 94 : la progression est gardée après chaque son terminé (`apres_son()`, nombre de sons du passage,
    signalements refaits), pas seulement à la fin : une machine perdue en cours de route ne fait rien perdre."""
    debut = time.monotonic()
    limite_s = duree_passage(limite_heures)  # ordre n° 55 : 45 minutes au plus
    sb = connexion()
    regles, reglages = charger_regles(), charger_reglages()
    bilan = Bilan()
    # Ordre n° 55 : à 85 % du budget de minutes GitHub, plus aucun son ce mois-ci (les signalements restent en attente).
    budget = lire_budget(sb)
    if budget and budget.atteint:
        publier(f"## {TITRE}\n\n⏸️ {MSG_BUDGET}\n\n{budget.texte()}\n")
        noter_sons(0)
        return 0
    dossier = Path(tempfile.mkdtemp(prefix="voix-"))
    dossier_reference = DOSSIER / "reference"
    # Ordre n° 47 : les sons signalés depuis la classe s'ajoutent aux éléments à refaire.
    signales = ids_signales(sb)
    forcer = forcer | signales
    reussis: list[str] = []
    etapes_attendues: dict[str, int] = {}
    marques: set[str] = set()

    def progression() -> None:
        """Ordre n° 94 : après chaque son terminé. Jamais bloquant."""
        noter_sons(bilan.generes + bilan.reutilises)
        nouveaux = [i for i in refaits_a_marquer(signales, tous_reussis(reussis, etapes_attendues)) if i not in marques]
        if nouveaux and marquer_refaits(sb, nouveaux):
            marques.update(nouveaux)
            bilan.signales_refaits = len(marques)
        if apres_son is not None:
            try:
                apres_son()
            except Exception:  # noqa: BLE001
                pass

    try:
        elements = collecter(sb, regles, reglages, forcer, bilan.sans_voix)
        bilan.a_faire = len(elements)
        for e in elements:
            if e.etape is not None:
                etapes_attendues[e.id] = etapes_attendues.get(e.id, 0) + 1
        elements = passe_reutilisation(sb, elements, regles, bilan, forcer) if elements else elements
        if not elements:
            bilan.total_s = time.monotonic() - debut
            return 0
        manquantes = voix_absentes(sb, elements)
        for voix, nom in manquantes.items():
            bilan.erreurs.append(f"{nom} : voix de référence « {voix} » introuvable dans voix-reference")
        elements = [e for e in elements if e.voix not in manquantes]
        if not elements:
            return 1

        from mbeta.synthese import Synthetiseur

        synth = None
        moyenne = 60.0
        faits: dict[str, str] = {}  # empreinte → fichier fabriqué pendant cette exécution (la voix est dans l'empreinte)
        n = 0
        # Un professeur après l'autre : sa voix de référence est téléchargée, utilisée, puis effacée.
        for voix, groupe in par_voix(elements):
            if bilan.arret_temps:
                break
            reference = dossier_reference / Path(voix).name
            reference.parent.mkdir(parents=True, exist_ok=True)
            reference.write_bytes(sb.telecharger(BUCKET_REFERENCE, voix))
            try:
                if synth is None:
                    synth = Synthetiseur(reglages, reference, creer_ecouteur(reglages, bilan))
                    bilan.chargement_s = synth.chargement_s
                    print(f"Modèle chargé en {duree_lisible(synth.chargement_s)}. {len(elements)} élément(s) à générer.", flush=True)
                else:
                    synth.changer_voix(reference)
                print(f"{groupe[0].nom_professeur} : {len(groupe)} élément(s).", flush=True)
                for el in groupe:
                    n += 1
                    if el.empreinte in faits and el.id not in forcer and el.genre != "promo":
                        try:  # même texte (et même voix) déjà fabriqué dans cette exécution : réutilisation
                            reutiliser(sb, el, faits[el.empreinte], regles)
                            bilan.reutilises += 1
                            bilan.compter(el.genre)
                            progression()
                            continue
                        except Exception:  # noqa: BLE001
                            pass
                    ecoule = time.monotonic() - debut
                    if ecoule + 3 * moyenne + 300 > limite_s:
                        bilan.arret_temps = True
                        break
                    # Avant chaque nouveau son : le budget du mois.
                    b = lire_budget(sb)
                    if b and b.atteint:
                        bilan.budget_atteint = True
                        bilan.arret_temps = True
                        break
                    t0 = time.monotonic()
                    try:
                        if traiter(sb, synth, el, regles, reglages, dossier, bilan):
                            reussis.append(el.id)
                        if essayes is not None:
                            essayes.add(el.id)

                        bilan.generes += 1
                        bilan.compter(el.genre)
                        if el.genre != "promo":
                            faits[el.empreinte] = el.chemin
                    except Exception as e:  # un élément en erreur n'arrête pas les autres
                        bilan.erreurs.append(f"{el.genre} {el.id} ({el.statut}) : {type(e).__name__} — {str(e)[:200]}")
                    progression()  # ordre n° 94 : après chaque son terminé
                    moyenne = 0.7 * moyenne + 0.3 * (time.monotonic() - t0) if n > 1 else time.monotonic() - t0
                    print(f"[{n}/{len(elements)}] {el.genre} {el.id} — {time.monotonic() - t0:.0f} s", flush=True)
            finally:
                # L'enregistrement de la voix ne reste jamais sur la machine.
                reference.unlink(missing_ok=True)
    except ErreurSupabase as e:
        bilan.erreurs.append(str(e))
    finally:
        # Sons signalés refaits et validés par l'écoute : marqués refaits. Les douteux restent signalés (passage suivant).
        # Ordre n° 54 : un tracé signalé n'est refait que si TOUTES ses étapes ont été refaites sans doute.
        faits_signales = [i for i in refaits_a_marquer(signales, tous_reussis(reussis, etapes_attendues)) if i not in marques]
        if faits_signales and marquer_refaits(sb, faits_signales):
            marques.update(faits_signales)
        bilan.signales_refaits = len(marques)
        bilan.progression_echecs = miroir_echecs()
        shutil.rmtree(dossier_reference, ignore_errors=True)
        shutil.rmtree(dossier, ignore_errors=True)
        bilan.total_s = time.monotonic() - debut
        publier(bilan.texte())
        noter_sons(bilan.generes + bilan.reutilises)
    return 1 if bilan.erreurs and bilan.generes == 0 else 0


def essai(texte: str, sortie: Path, reference: Path | None, voix: str = FICHIER_REFERENCE) -> int:
    """Un seul fichier local, sans rien écrire dans Supabase."""
    from mbeta.synthese import Synthetiseur, en_mp3

    reglages, regles = charger_reglages(), charger_regles()
    norm = normaliser(texte, regles)
    print(f"Texte prononcé : {norm}")
    telecharge = False
    if reference is None and os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_ROLE_KEY"):
        reference = DOSSIER / "reference" / Path(voix).name
        reference.parent.mkdir(parents=True, exist_ok=True)
        reference.write_bytes(connexion().telecharger(BUCKET_REFERENCE, voix))
        telecharge = True
    if reference is None:
        print("Attention : pas d'enregistrement de référence, la voix intégrée du modèle est utilisée.")
    try:
        synth = Synthetiseur(reglages, reference)
        t0 = time.monotonic()
        res = synth.generer(norm)
        son = res.son
        calcul = time.monotonic() - t0
        if res.repris:
            print("Fin de phrase reprise." + (" Elle reste douteuse : écoutez-la." if res.douteux else ""))
        en_mp3(son, synth.sr, sortie, int(reglages["mp3_kbps"]), int(reglages["frequence_hz"]))
        duree = len(son) / synth.sr
        print(f"Fichier : {sortie} — {duree:.1f} s de son en {calcul:.1f} s ({calcul / max(duree, 0.01):.1f} s de calcul par seconde de son)")
    finally:
        if telecharge and reference is not None:
            shutil.rmtree(reference.parent, ignore_errors=True)
    return 0


def mesure() -> int:
    """Mesure de vitesse avec la voix intégrée du modèle : ne touche ni à Supabase ni à la voix du client."""
    from mbeta.synthese import Synthetiseur, en_mp3

    debut = time.monotonic()
    reglages, regles = charger_reglages(), charger_regles()
    bilan = Bilan(a_faire=len(PHRASES_MESURE))
    # Ordre n° 47 : l'écoute est mesurée aussi (temps ajouté par son, dans le compte rendu).
    synth = Synthetiseur(reglages, None, creer_ecouteur(reglages, bilan))
    bilan.chargement_s = synth.chargement_s
    dossier = Path(tempfile.mkdtemp(prefix="mesure-"))
    try:
        for i, phrase in enumerate(PHRASES_MESURE):
            t0 = time.monotonic()
            ecoute_avant = synth.ecouteur.temps_s if synth.ecouteur is not None else 0.0
            res = synth.generer(normaliser(phrase, regles))
            son = res.son
            bilan.calcul_s += time.monotonic() - t0
            if synth.ecouteur is not None:
                bilan.ecoute_s += synth.ecouteur.temps_s - ecoute_avant
                bilan.ecoutes += 1
            bilan.reprises += int(res.repris)
            if res.douteux:
                bilan.douteux.append(f"phrase d'essai {i + 1} — {' ; '.join(res.raisons) or 'douteuse'} : « {apercu(phrase)} »" + (f" — entendu : « {apercu(res.entendu)} »" if res.entendu else ""))
            bilan.son_s += len(son) / synth.sr
            en_mp3(son, synth.sr, dossier / f"{i}.mp3")
            bilan.generes += 1
            print(f"[{i + 1}/{len(PHRASES_MESURE)}] {len(son) / synth.sr:.1f} s de son en {time.monotonic() - t0:.1f} s", flush=True)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
        bilan.total_s = time.monotonic() - debut
        texte = bilan.texte(f"{TITRE} — mesure de vitesse (voix intégrée du modèle)")
        if bilan.vitesse:
            # Estimation : une leçon ≈ 10 minutes de son.
            minutes_lecon = 10 * bilan.vitesse + 1
            texte += (
                f"\nEstimation : une leçon d'environ 10 minutes de son demanderait **{minutes_lecon:.0f} minutes** "
                f"de calcul, soit environ **{2000 / minutes_lecon:.0f} leçons** pour 2 000 minutes GitHub par mois.\n"
            )
        publier(texte)
    return 0


class _Tout(frozenset):
    """« Tous les éléments » : sert au mode contrôle pour lister aussi les sons déjà faits."""

    def __contains__(self, _x: object) -> bool:  # noqa: D105
        return True


def sons_a_controler(elements: list[Element]) -> list[Element]:
    """Les éléments qui ont déjà un son (mode contrôle : on réécoute, on ne refait rien)."""
    # Ordre n° 92 : les scènes publicitaires sont écoutées à la fabrication (et vite effacées) : pas de contrôle.
    return [e for e in elements if e.ancien_audio_key and e.genre != "promo"]


class Douteux(tuple):
    """Un son douteux du mode contrôle : (élément, taux, entendu), plus ses raisons et ses passages de bruit (ordre n° 90)."""

    def __new__(cls, el: Element, taux: float | None, entendu: str, raisons: tuple[str, ...] = (RAISON,), bruits: tuple = ()):
        d = super().__new__(cls, (el, taux, entendu))
        d.raisons, d.bruits = tuple(raisons), tuple(bruits)
        return d


def ligne_controle(d: Douteux) -> str:
    """Une ligne du compte rendu du contrôle : raisons, taux et bruits (des nombres seulement), jamais de texte en public."""
    el, t, entendu = d
    ligne = ligne_douteuse(el, d.raisons, entendu if RAISON in d.raisons else "")
    if t is not None:
        ligne += f" (taux {t:.2f})"
    if d.bruits:
        ligne += " — " + ", ".join(p.texte() for p in d.bruits[:3])
    return ligne


def controler(sb: Supabase, elements: list[Element], ecouteur, reglages, telecharger, faits: set[str] | None = None, fin: float | None = None, sauver=None) -> list[Douteux]:
    """Réécoute chaque son déjà fabriqué ; renvoie les douteux (élément, taux, entendu). `telecharger(clé) → chemin`.

    Ordre n° 55 : `faits` (clés déjà réécoutées dans ce tour) est complété au fur et à mesure ; `fin` (time.monotonic)
    arrête proprement avant la limite ; `sauver(faits)` garde la progression pour le passage suivant.
    Ordre n° 90 : la même écoute (bornes des mots) repère aussi le bruit (raison « bruit »).
    """
    re_ = reglages_ecoute(reglages)
    rb = reglages_bruit(reglages)
    douteux = []
    for el in sons_a_controler(elements):
        cle = str(el.ancien_audio_key)
        if faits is not None and cle in faits:
            continue
        if fin is not None and time.monotonic() >= fin:
            break
        chemin = telecharger(cle)
        if hasattr(ecouteur, "ecouter_fichier"):
            entendu, bornes, son, sr = ecouteur.ecouter_fichier(str(chemin), el.langue)
        else:
            entendu, bornes, son, sr = ecouteur.transcrire_fichier(str(chemin), el.langue), [], None, 0
        j = juger(el.texte_normalise, entendu, re_, el.langue)
        # Même règle que la coupe de la traîne : un passage n'est placé « en fin de son » que si le dernier mot entendu
        # est le dernier mot du texte ; sinon, le son est jugé tel quel (aucun passage n'est dit « en fin de son »).
        fin_sure = fin_de_parole_sure(el.texte_normalise, bornes, el.langue)
        bruits = passages_bruyants(son, sr, bornes, rb, fin_sure) if son is not None else []
        raisons = ((RAISON,) if j.douteux else ()) + ((RAISON_BRUIT,) if bruits else ())
        if raisons:
            douteux.append(Douteux(el, j.taux, entendu, raisons, tuple(bruits)))
        if faits is not None:
            faits.add(cle)
            if sauver:  # ordre n° 94 : après chaque son réécouté (une machine perdue ne fait rien perdre)
                sauver(faits)
    return douteux


def controle(limite_heures: float, refaire_douteux: bool) -> int:
    """Mode « controle » : réécoute les sons déjà fabriqués, liste les douteux ; les refait si demandé.

    Ordre n° 55 : 45 minutes au plus par passage ; il reprend là où il s'était arrêté (progression gardée en cache)
    et demande qu'il reste au moins 300 minutes GitHub dans le budget du mois.
    """
    debut = time.monotonic()
    fin = debut + duree_passage(limite_heures) - 120
    # Ordre n° 90 (« Contrôle et réparation ») : l'écoute s'arrête à mi-passage, pour laisser le temps de refaire.
    fin_ecoute = debut + (fin - debut) / 2 if refaire_douteux else fin
    sb = connexion()
    regles, reglages = charger_regles(), charger_reglages()
    dossier = Path(tempfile.mkdtemp(prefix="controle-"))
    en_attente: set[str] = set()
    lignes = [f"## {TITRE} — contrôle par l'écoute", ""]
    budget = lire_budget(sb)
    if budget and not budget.controle_permis:
        publier("\n".join(lignes + [f"⏸️ {MSG_BUDGET if budget.atteint else MSG_CONTROLE}", "", budget.texte()]) + "\n")
        noter_sons(0)
        return 0
    # Ordre n° 94 : la progression est recopiée dans le stockage après chaque son ; au début, la copie du stockage est
    # reprise si elle est plus récente que celle du cache (machine perdue : le cache n'avait pas été gardé).
    activer_miroir(lambda donnees: sb.televerser(SEAU_PROGRES, CHEMIN_PROGRES_STOCKAGE, donnees, "application/json"))
    repris_stockage = restaurer_progres(lambda: _lire_stockage(sb))
    faits = lire_progres()
    try:
        from mbeta.ecoute import Ecouteur

        ecouteur = Ecouteur(str(reglages_ecoute(reglages)["ecoute_modele"]))
        elements = sons_a_controler(collecter(sb, regles, reglages, _Tout()))
        cles = {str(e.ancien_audio_key) for e in elements}
        # Ordre n° 90 : les douteux trouvés avant mais pas encore refaits (le temps manquait) passent d'abord.
        en_attente = (lire_a_refaire() & {e.id for e in elements}) if refaire_douteux else set()
        faits &= cles  # sons disparus depuis : oubliés
        if cles and faits >= cles:
            faits = set()  # tour précédent fini : un nouveau tour commence
        deja = len(faits)

        def telecharger(cle: str) -> Path:
            f = dossier / (cle.replace("/", "_") or "son.mp3")
            f.write_bytes(sb.telecharger(BUCKET_SONS, cle))
            return f

        try:
            douteux = controler(sb, elements, ecouteur, reglages, telecharger, faits, fin_ecoute, ecrire_progres)
        finally:
            ecrire_progres(set() if faits >= cles else faits)
        par_son = ecouteur.temps_s / ecouteur.nombre if ecouteur.nombre else 0.0
        restants = len(cles - faits)
        lignes += [
            f"- Sons réécoutés : **{ecouteur.nombre}** (modèle « {ecouteur.modele_nom} », {par_son:.1f} s par son)",
            f"- Déjà réécoutés dans ce tour (passages précédents) : **{deja}**" + (" (progression reprise du stockage)" if repris_stockage else ""),
            f"- Restants pour le prochain passage : **{restants}**" if restants else "- ✅ Tour complet : tous les sons ont été réécoutés.",
            f"- Sons douteux : **{len(douteux)}** (dont bruit : **{sum(1 for d in douteux if RAISON_BRUIT in d.raisons)}**)",
        ]
        if refaire_douteux:
            lignes.append(f"- Douteux en attente d'un passage précédent : **{len(en_attente)}**")
        if budget:
            lignes.append(f"- {budget.texte()}")
        if douteux:
            lignes += ["", "### Sons douteux", ""]
            lignes += [f"- {ligne_controle(d)}" for d in douteux[:200]]
            lignes += ["", "Identifiants (à coller dans « Identifiants à refaire ») :", "", "`" + ",".join(el.id for el, _, _ in douteux) + "`"]
    except ErreurSupabase as e:
        lignes.append(f"❌ {e}")
        publier("\n".join(lignes) + "\n")
        return 1
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    lignes.append(f"- Durée : {duree_lisible(time.monotonic() - debut)}")
    publier("\n".join(lignes) + "\n")
    noter_sons(ecouteur.nombre)
    if refaire_douteux:
        a_refaire = en_attente | {el.id for el, _, _ in douteux}
        if not a_refaire:
            return 0
        # Gardés avant de refaire : ce qui n'a pas pu être refait (temps écoulé) reprend au passage suivant.
        ecrire_progres(lire_progres(), a_refaire=a_refaire)
        essayes: set[str] = set()
        reste = max(0.1, (fin - time.monotonic()) / 3600)
        try:
            # Ordre n° 94 : après chaque son refait, la liste des douteux restants est gardée (et recopiée).
            return generer(reste, frozenset(a_refaire), essayes, lambda: ecrire_progres(lire_progres(), a_refaire=a_refaire - essayes))
        finally:
            ecrire_progres(lire_progres(), a_refaire=a_refaire - essayes)
    return 0


def _lire_stockage(sb: Supabase) -> bytes | None:
    """La copie de la progression dans le stockage (None si elle n'existe pas encore)."""
    try:
        return sb.telecharger(SEAU_PROGRES, CHEMIN_PROGRES_STOCKAGE)
    except Exception:  # noqa: BLE001
        return None


def verifier_controle() -> int:
    """Ordre n° 55 : le mode contrôle ne démarre (installation comprise) que s'il reste au moins 300 minutes GitHub."""
    budget = lire_budget(connexion())
    permis = budget is None or budget.controle_permis
    sortie_github("a_faire", "true" if permis else "false")
    if permis:
        publier("Mode contrôle : les sons déjà fabriqués vont être réécoutés (rien n'est refait sans « refaire_douteux : oui »), 45 minutes au plus, en reprenant là où le dernier passage s'était arrêté.")
    else:
        publier(f"⏸️ {MSG_BUDGET if budget.atteint else MSG_CONTROLE}\n\n{budget.texte()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Voix des professeurs virtuels : génération des sons des leçons.")
    p.add_argument("--verifier", action="store_true", help="vérification rapide (rien n'est produit)")
    p.add_argument("--simulation", action="store_true", help="liste ce qui serait généré, sans rien produire")
    p.add_argument("--essai", metavar="TEXTE", help="fabrique un seul fichier local, sans rien écrire dans Supabase")
    p.add_argument("--sortie", default="essai.mp3", help="fichier produit par --essai")
    p.add_argument("--reference", help="enregistrement de référence local pour --essai")
    p.add_argument("--voix", default=FICHIER_REFERENCE, help="voix de référence (fichier de voix-reference) pour --essai")
    p.add_argument("--mesure", action="store_true", help="mesure la vitesse avec la voix intégrée du modèle")
    p.add_argument("--refaire", default="", help="identifiants (séparés par des virgules) à refaire même s'ils ont un son")
    p.add_argument("--limite-heures", type=float, default=5.0, help="arrêt propre avant cette durée (5 h par défaut)")
    p.add_argument("--controle", action="store_true", help="réécoute les sons déjà fabriqués et liste les douteux (rien n'est refait)")
    p.add_argument("--refaire-douteux", action="store_true", help="avec --controle : refait directement les sons douteux")
    p.add_argument("--verifier-controle", action="store_true", help="ordre n° 55 : le mode contrôle a-t-il le budget de minutes (300 minutes au moins) ?")
    a = p.parse_args(argv)
    forcer = frozenset(x.strip() for x in a.refaire.replace(";", ",").split(",") if x.strip())
    if a.essai is not None:
        return essai(a.essai, Path(a.sortie), Path(a.reference) if a.reference else None, a.voix)
    if a.mesure:
        return mesure()
    if a.verifier_controle:
        return verifier_controle()
    if a.controle:
        return controle(a.limite_heures, a.refaire_douteux)
    if a.verifier or a.simulation:
        return verifier(simulation=a.simulation, forcer=forcer)
    return generer(a.limite_heures, forcer)


if __name__ == "__main__":
    sys.exit(main())
