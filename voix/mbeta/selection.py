"""Choix des éléments à faire lire par les professeurs virtuels (fiche, titres, phrases, exemples, exercices) et chemin de leurs sons.

Un professeur par matière (mise à jour de la base n° 15) : chacun lit ses phrases et les leçons de sa matière,
avec sa propre voix de référence.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Iterable

from .rapport import MSG_VOIX_SECOURS
from .langues import langue_valide, morceaux_de_langue, texte_d_empreinte
from .texte import empreinte, normaliser
from .textes_etude import a_lire, langue_du_texte, preparer_texte
from .textes_lus import texte_exercice, texte_figure, texte_partie, texte_phrase, textes_fiche

BUCKET_SONS = "lecons-audio"
BUCKET_REFERENCE = "voix-reference"
# Ordre n° 92 (base n° 76) : les sons des scènes publicitaires lues par M. Beta (publicite/sons/<scène>.mp3).
BUCKET_PUBLICITE = "publicite"
STATUT_PUBLICITE = "publicite"
# Voix de référence de M. Beta, le premier professeur : ses empreintes restent inchangées (aucun son refait).
FICHIER_REFERENCE = "m-beta.wav"

# Ordre de priorité : d'abord ce que voient les élèves.
PRIORITE = {"publie": 0, "approuve": 1, "soumis": 2}
STATUTS_A_TRAITER = tuple(PRIORITE)

TABLES = {
    "phrase": "lesson_sentences",
    "exemple": "lesson_examples",
    "partie": "lesson_sections",
    "exercice": "exercises",
    "fiche": "lesson_version_clips",
    "mbeta": "mbeta_phrases",
    # Ordre n° 53 (base n° 43) : la description d'une image (type de son « figure »).
    "figure": "lesson_figures",
    # Ordre n° 54 (base n° 44) : une étape d'un tracé (un son par étape, dans lesson_figures.step_audio).
    "etape": "lesson_figures",
    # Ordre n° 92 (base n° 76) : une scène de vidéo publicitaire lue par M. Beta (voice = 'mbeta').
    "promo": "promo_scenes",
    # Ordre n° 98 (base n° 79) : un texte d'étude lu par le professeur (read_aloud), paragraphe par paragraphe.
    "texte": "lesson_texts",
}
# Tables à part : jamais dans l'index de réutilisation des sons de leçons (autre seau de stockage).
TABLES_A_PART = ("promo_scenes",)
# Les phrases courtes des professeurs (accueil, « Très bien ! »…) sont rangées sous ce dossier.
DOSSIER_PHRASES = "phrases"
# Ancienne table des sons de fiche (mise à jour n° 5) : lue seulement, pour réutiliser ses sons sans calcul.
ANCIENNES_TABLES = ("lesson_audio_clips",)
# Libellés du compte rendu
NOMS_GENRES = {"mbeta": "phrases des professeurs", "fiche": "fiche", "partie": "titres de parties", "phrase": "phrases", "exemple": "exemples", "exercice": "exercices", "figure": "images", "etape": "étapes de tracés", "promo": "scènes publicitaires", "texte": "textes d’étude"}


@dataclass(frozen=True)
class Element:
    """Une phrase ou un exemple qui a besoin d'un son."""

    genre: str  # phrase, exemple, partie, exercice ou fiche
    id: str
    lesson_id: str
    version_id: str
    statut: str
    texte: str
    texte_normalise: str
    empreinte: str
    ancien_audio_key: str | None
    ordre: tuple[int, int]  # (ordre de la partie, ordre dans la partie)
    partie_fiche: str | None = None  # titre, objectifs, situation ou consigne (genre « fiche »)
    professeur: str | None = None  # identifiant du professeur virtuel (None : ancien fonctionnement, M. Beta seul)
    nom_professeur: str = "M. Beta"
    voix: str = FICHIER_REFERENCE  # fichier de la voix de référence dans « voix-reference »
    langue: str = "fr"  # ordre n° 47 : langue de la matière, pour l'écoute (fr, en, es, de) ; n° 49 : langue de l'élément
    # Ordre n° 49 : (texte normalisé, langue) de chaque morceau ; vide : un seul morceau, dans `langue`.
    morceaux: tuple[tuple[str, str], ...] = ()
    # Ordre n° 54 : rang de l'étape d'un tracé (genre « etape » ; `id` est celui de la figure).
    etape: int | None = None
    # Ordre n° 98 : pause (ms) avant chaque morceau d'un texte d'étude (0,6 s entre deux paragraphes) ; vide : comme avant.
    pauses: tuple[int, ...] = ()

    @property
    def morceaux_lus(self) -> tuple[tuple[str, str], ...]:
        return self.morceaux or ((self.texte_normalise, self.langue),)

    @property
    def table(self) -> str:
        return TABLES[self.genre]

    @property
    def bucket(self) -> str:
        """Ordre n° 92 : le seau du son (« publicite » pour une scène publicitaire, sinon celui des leçons)."""
        return BUCKET_PUBLICITE if self.genre == "promo" else BUCKET_SONS

    @property
    def chemin(self) -> str:
        if self.genre == "promo":
            return chemin_promo(self.id)
        if self.genre == "mbeta":
            return chemin_phrase(self.id, self.empreinte, self.professeur)
        if self.genre == "fiche":
            return chemin_fiche(self.lesson_id, self.version_id, str(self.partie_fiche), self.empreinte)
        if self.genre == "etape":
            return chemin_fichier(self.lesson_id, self.version_id, "etape", f"{self.id}-{self.etape}", self.empreinte)
        return chemin_fichier(self.lesson_id, self.version_id, self.genre, self.id, self.empreinte)


def chemin_phrase(phrase_id: str, empreinte_hex: str, professeur: str | None = None) -> str:
    """phrases/<id professeur>/<id phrase>-<12 caractères>.mp3 (ancien chemin, sans professeur : phrases/<id phrase>-…)."""
    if professeur:
        return f"{DOSSIER_PHRASES}/{professeur}/{phrase_id}-{empreinte_hex[:12]}.mp3"
    return f"{DOSSIER_PHRASES}/{phrase_id}-{empreinte_hex[:12]}.mp3"


def chemin_promo(scene_id: str) -> str:
    """Ordre n° 92 : sons/<id de la scène>.mp3 dans le seau « publicite » (toujours le même chemin, remplacé)."""
    return f"sons/{scene_id}.mp3"


def chemin_fiche(lesson_id: str, version_id: str, partie: str, empreinte_hex: str) -> str:
    """<id leçon>/<id version>/fiche-<titre|objectifs|situation|consigne>-<12 caractères>.mp3"""
    return f"{lesson_id}/{version_id}/fiche-{partie}-{empreinte_hex[:12]}.mp3"


def chemin_fichier(lesson_id: str, version_id: str, genre: str, element_id: str, empreinte_hex: str) -> str:
    """<id leçon>/<id version>/<phrase|exemple|partie|exercice>-<id>-<12 premiers caractères de l'empreinte>.mp3"""
    if genre not in TABLES or genre == "fiche":
        raise ValueError(f"genre inconnu : {genre}")
    return f"{lesson_id}/{version_id}/{genre}-{element_id}-{empreinte_hex[:12]}.mp3"


def preparer(texte: str, langue: str, regles, reglages) -> tuple[str, str, tuple[tuple[str, str], ...]] | None:
    """Ordre n° 49 : (texte normalisé, empreinte, morceaux de langue) ; None s'il n'y a rien à dire.

    Les règles de prononciation (françaises) ne s'appliquent qu'aux morceaux en français.
    Un texte sans balise, en français, donne exactement le même texte normalisé et la même empreinte qu'avant.
    """
    morceaux = []
    for l, t in morceaux_de_langue(texte, langue):
        n = normaliser(t, regles if l == "fr" else [])
        if n:
            morceaux.append((n, l))
    if not morceaux:
        return None
    norm = " ".join(t for t, _ in morceaux)
    attendu = empreinte(texte_d_empreinte([(l, t) for t, l in morceaux], langue), reglages)
    return norm, attendu, tuple(morceaux)


def besoin_de_son(audio_key: str | None, audio_text_hash: str | None, attendu: str) -> bool:
    """Vrai si le son manque, a été invalidé (empreinte vide) ou ne correspond plus au texte/réglages."""
    return not audio_key or not audio_text_hash or audio_text_hash != attendu


def elements_a_generer(
    versions: Iterable[dict[str, Any]],
    sections: Iterable[dict[str, Any]],
    phrases: Iterable[dict[str, Any]],
    exemples: Iterable[dict[str, Any]],
    regles: list[dict[str, Any]],
    reglages: dict[str, Any],
    forcer: frozenset[str] = frozenset(),
    langue: str = "fr",
    figures: Iterable[dict[str, Any]] = (),
) -> list[Element]:
    """Liste, par priorité (publiée, approuvée, envoyée), des éléments dont le son est à (re)faire.

    `forcer` : identifiants à refaire même si leur son est à jour (fin de phrase douteuse).
    `figures` (ordre n° 53) : les images ; leur son lit la description, sinon la légende.
    """
    par_version = {v["id"]: v for v in versions if v.get("status") in PRIORITE}
    par_section = {s["id"]: s for s in sections if s.get("version_id") in par_version}
    resultat: list[Element] = []
    for genre, lignes in (("phrase", phrases), ("exemple", exemples), ("figure", figures)):
        for ligne in lignes:
            section = par_section.get(ligne.get("section_id"))
            if not section:
                continue
            if genre == "figure" and est_trace(ligne):
                continue  # ordre n° 54 : un tracé n'a pas de son global, mais un son par étape (voir elements_etapes)
            version = par_version[section["version_id"]]
            # Ordre n° 48 : le texte dit s'il existe ; n° 53 : une image lit sa description, sinon sa légende.
            texte = texte_figure(ligne) if genre == "figure" else texte_phrase(ligne)
            lang = langue_valide(ligne.get("lang"), langue)  # ordre n° 49 : null = langue de la matière
            prep = preparer(texte, lang, regles, reglages)
            if not prep:
                continue  # rien à dire
            norm, attendu, morceaux = prep
            if str(ligne["id"]) not in forcer and not besoin_de_son(ligne.get("audio_key"), ligne.get("audio_text_hash"), attendu):
                continue
            resultat.append(
                Element(
                    genre=genre,
                    id=str(ligne["id"]),
                    lesson_id=str(version["lesson_id"]),
                    version_id=str(version["id"]),
                    statut=str(version["status"]),
                    texte=texte,
                    texte_normalise=norm,
                    empreinte=attendu,
                    ancien_audio_key=ligne.get("audio_key") or None,
                    ordre=(int(section.get("sort_order") or 0), int(ligne.get("sort_order") or 0)),
                    langue=lang,
                    morceaux=morceaux if len(morceaux) > 1 or lang != "fr" else (),
                )
            )
    resultat.sort(key=lambda e: (PRIORITE[e.statut], e.lesson_id, e.version_id, e.ordre, e.genre, e.id))
    return resultat


def elements_textes(
    versions: Iterable[dict[str, Any]],
    sections: Iterable[dict[str, Any]],
    textes: Iterable[dict[str, Any]],
    regles: list[dict[str, Any]],
    reglages: dict[str, Any],
    forcer: frozenset[str] = frozenset(),
    langue: str = "fr",
) -> list[Element]:
    """Ordre n° 98 (base n° 79) : les textes d'étude à lire (read_aloud), dans leur langue (sinon celle de la matière).

    Un texte sans lecture demandée n'a pas de son (la classe et la vidéo laissent un temps de lecture)."""
    par_version = {v["id"]: v for v in versions if v.get("status") in PRIORITE}
    par_section = {s["id"]: s for s in sections if s.get("version_id") in par_version}
    out: list[Element] = []
    for ligne in a_lire(textes):
        section = par_section.get(ligne.get("section_id"))
        if not section:
            continue
        version = par_version[section["version_id"]]
        lang = langue_du_texte(ligne, langue)
        prep = preparer_texte(ligne, lang, regles, reglages)
        if not prep:
            continue
        norm, attendu, morceaux, pauses = prep
        ident = str(ligne["id"])
        if ident not in forcer and not besoin_de_son(ligne.get("audio_key"), ligne.get("audio_text_hash"), attendu):
            continue
        out.append(Element(
            genre="texte", id=ident, lesson_id=str(version["lesson_id"]), version_id=str(version["id"]), statut=str(version["status"]),
            texte=str(ligne.get("text") or ""), texte_normalise=norm, empreinte=attendu, ancien_audio_key=ligne.get("audio_key") or None,
            ordre=(int(section.get("sort_order") or 0), int(ligne.get("sort_order") or 0)), langue=lang, morceaux=morceaux, pauses=pauses,
        ))
    return out


def est_trace(ligne: dict[str, Any]) -> bool:
    """Ordre n° 54 : figure de genre « trace » (lesson_figures.kind)."""
    return ligne.get("kind") == "trace"


def etapes_du_trace(ligne: dict[str, Any]) -> list[str]:
    """Ce que dit le professeur à chaque étape d'un tracé (spec.etapes[].dit), dans l'ordre."""
    spec = ligne.get("spec")
    etapes = spec.get("etapes") if isinstance(spec, dict) else None
    if not isinstance(etapes, list):
        return []
    return [str(e.get("dit") or "") if isinstance(e, dict) else "" for e in etapes]


def sons_des_etapes(ligne: dict[str, Any]) -> list[dict[str, Any]]:
    """lesson_figures.step_audio : [{hash, key}] dans l'ordre des étapes (absent : liste vide)."""
    v = ligne.get("step_audio")
    return [x if isinstance(x, dict) else {} for x in v] if isinstance(v, list) else []


def elements_etapes(
    versions: Iterable[dict[str, Any]],
    sections: Iterable[dict[str, Any]],
    figures: Iterable[dict[str, Any]],
    regles: list[dict[str, Any]],
    reglages: dict[str, Any],
    forcer: frozenset[str] = frozenset(),
    langue: str = "fr",
) -> list[Element]:
    """Ordre n° 54 : un son par étape de chaque tracé, lu dans la langue de la figure (sinon celle de la matière).

    Seules les étapes dont l'empreinte a changé sont refaites ; un signalement de la figure (son id dans `forcer`)
    refait toutes ses étapes.
    """
    par_version = {v["id"]: v for v in versions if v.get("status") in PRIORITE}
    par_section = {s["id"]: s for s in sections if s.get("version_id") in par_version}
    out: list[Element] = []
    for ligne in figures:
        section = par_section.get(ligne.get("section_id"))
        if not section or not est_trace(ligne):
            continue
        version = par_version[section["version_id"]]
        lang = langue_valide(ligne.get("lang"), langue)
        sons = sons_des_etapes(ligne)
        force = str(ligne["id"]) in forcer
        for i, dit in enumerate(etapes_du_trace(ligne)):
            prep = preparer(dit, lang, regles, reglages)
            if not prep:
                continue
            norm, attendu, morceaux = prep
            actuel = sons[i] if i < len(sons) else {}
            if not force and not besoin_de_son(actuel.get("key"), actuel.get("hash"), attendu):
                continue
            out.append(
                Element(
                    genre="etape",
                    id=str(ligne["id"]),
                    lesson_id=str(version["lesson_id"]),
                    version_id=str(version["id"]),
                    statut=str(version["status"]),
                    texte=dit,
                    texte_normalise=norm,
                    empreinte=attendu,
                    ancien_audio_key=actuel.get("key") or None,
                    ordre=(int(section.get("sort_order") or 0), int(ligne.get("sort_order") or 0) * 100 + i),
                    langue=lang,
                    morceaux=morceaux if len(morceaux) > 1 or lang != "fr" else (),
                    etape=i,
                )
            )
    return out


def index_des_sons(lignes: Iterable[dict[str, Any]]) -> dict[str, list[str]]:
    """Empreinte → fichiers déjà fabriqués (lignes avec audio_key ET audio_text_hash)."""
    index: dict[str, list[str]] = {}
    for ligne in lignes:
        cle, h = ligne.get("audio_key"), ligne.get("audio_text_hash")
        if cle and h and cle not in index.setdefault(h, []):
            index[h].append(cle)
    return index


def candidats_reutilisation(el: Element, index: dict[str, list[str]]) -> list[str]:
    """Fichiers déjà fabriqués avec la même empreinte (ceux de la même leçon d'abord)."""
    cles = list(index.get(el.empreinte, []))
    return sorted(cles, key=lambda c: (not c.startswith(f"{el.lesson_id}/"), c))


def meme_lecon(el: Element, cle: str) -> bool:
    """Le fichier est rangé sous la même leçon : on peut le désigner tel quel.

    Sinon (autre leçon), on le copie sous le chemin de cet élément, car la lecture des sons
    est permise selon la leçon indiquée au début du chemin.
    """
    return cle.startswith(f"{el.lesson_id}/")


def repartir(
    elements: list[Element], index: dict[str, list[str]], existe
) -> tuple[list[tuple[Element, str]], list[Element]]:
    """Sépare les éléments en (réutilisables sans calcul, à fabriquer).

    `existe(cle)` dit si le fichier est bien présent dans le stockage.
    """
    reutilisables: list[tuple[Element, str]] = []
    a_fabriquer: list[Element] = []
    for el in elements:
        trouve = next((c for c in candidats_reutilisation(el, index) if existe(c)), None)
        if trouve:
            reutilisables.append((el, trouve))
        else:
            a_fabriquer.append(el)
    return reutilisables, a_fabriquer


def _element(genre, ident, version, texte, regles, reglages, ligne, ordre, forcer, partie_fiche=None, langue="fr"):
    prep = preparer(texte, langue, regles, reglages)
    if not prep:
        return None
    norm, attendu, morceaux = prep
    if ident not in forcer and not besoin_de_son(ligne.get("audio_key"), ligne.get("audio_text_hash"), attendu):
        return None
    return Element(
        genre=genre, id=ident, lesson_id=str(version["lesson_id"]), version_id=str(version.get("id") or ""),
        statut=str(version["status"]), texte=texte, texte_normalise=norm, empreinte=attendu,
        ancien_audio_key=ligne.get("audio_key") or None, ordre=ordre, partie_fiche=partie_fiche,
        langue=langue, morceaux=morceaux if len(morceaux) > 1 or langue != "fr" else (),
    )


def elements_parties(versions, sections, regles, reglages, forcer=frozenset(), langue="fr") -> list[Element]:
    """Titres de parties des versions envoyées, approuvées ou publiées."""
    par_version = {v["id"]: v for v in versions if v.get("status") in PRIORITE}
    out = []
    for s in sections:
        v = par_version.get(s.get("version_id"))
        if not v:
            continue
        lang = langue_valide(s.get("lang"), langue)
        e = _element("partie", str(s["id"]), v, texte_partie(s, lang), regles, reglages, s, (int(s.get("sort_order") or 0), 0), forcer, langue=lang)
        if e:
            out.append(e)
    return out


def elements_exercices(versions, exercices, regles, reglages, forcer=frozenset(), langue="fr") -> list[Element]:
    """Énoncés d'exercices (jamais le corrigé)."""
    par_version = {v["id"]: v for v in versions if v.get("status") in PRIORITE}
    out = []
    for x in exercices:
        v = par_version.get(x.get("version_id"))
        if not v:
            continue
        lang = langue_valide(x.get("lang"), langue)
        e = _element("exercice", str(x["id"]), v, texte_exercice(x, lang), regles, reglages, x, (9999, int(x.get("sort_order") or 0)), forcer, langue=lang)
        if e:
            out.append(e)
    return out


def fiche_de_version(version: dict[str, Any], numero: Any) -> dict[str, Any]:
    """La fiche d'une version (mise à jour n° 6), avec le numéro de la leçon."""
    return {
        "number": numero,
        "title": version.get("title"),
        "objectives": version.get("objectives"),
        "learning_situation": version.get("learning_situation"),
        "situation_instruction": version.get("situation_instruction"),
    }


def elements_fiche(versions, lecons, clips, regles, reglages, forcer=frozenset()) -> list[Element]:
    """Titre, objectifs, situation et consigne de chaque version envoyée, approuvée ou publiée (fiche de la version)."""
    numeros = {l["id"]: l.get("number") for l in lecons}
    par_cle = {(c.get("version_id"), c.get("part")): c for c in clips}
    out = []
    for v in versions:
        if v.get("status") not in PRIORITE:
            continue
        fiche = fiche_de_version(v, numeros.get(v["lesson_id"]))
        for i, (partie, texte) in enumerate(textes_fiche(fiche).items()):
            ligne = par_cle.get((v["id"], partie), {})
            ident = f"{v['id']}:{partie}"
            e = _element("fiche", ident, v, texte, regles, reglages, ligne, (-1, i), forcer, partie_fiche=partie)
            if e:
                out.append(e)
    return out


def elements_mbeta(phrases, regles, reglages, forcer=frozenset()) -> list[Element]:
    """Les phrases courtes d'un professeur (table mbeta_phrases)."""
    v = {"lesson_id": DOSSIER_PHRASES, "id": "", "status": "publie"}
    out = []
    for p in phrases:
        # Ordre n° 49 : une phrase de professeur est lue dans SA langue (mbeta_phrases.lang, « fr » par défaut).
        e = _element("mbeta", str(p["id"]), v, str(p.get("text") or ""), regles, reglages, p, (int(p.get("sort_order") or 0), 0), forcer, langue=langue_valide(p.get("lang"), "fr"))
        if e:
            out.append(e)
    return out


def trier(elements: list[Element]) -> list[Element]:
    """Ordre n° 92 : les scènes publicitaires en attente d'abord (prioritaires) ; puis les phrases des professeurs ;
    puis les leçons publiées ; dans une leçon, la fiche puis le reste dans l'ordre."""
    return sorted(elements, key=lambda e: (e.genre != "promo", e.genre != "mbeta", PRIORITE.get(e.statut, -1), e.lesson_id, e.genre != "fiche", e.version_id, e.ordre, e.genre, e.id))


def elements_promo(videos, scenes, regles, reglages, forcer=frozenset()) -> list[Element]:
    """Ordre n° 92 : les scènes `voice = 'mbeta'` des vidéos publicitaires `en_attente` dont le son manque ou n'est plus à jour.
    `reglages` : ceux de la voix de M. Beta (reglages_du_professeur). Le texte est en français."""
    attente = {str(v["id"]) for v in videos if v.get("status") == "en_attente"}
    out = []
    for s in scenes:
        if s.get("voice") != "mbeta" or str(s.get("video_id")) not in attente:
            continue
        v = {"lesson_id": STATUT_PUBLICITE, "id": str(s["video_id"]), "status": STATUT_PUBLICITE}
        e = _element("promo", str(s["id"]), v, str(s.get("spoken_text") or ""), regles, reglages, s, (int(s.get("sort_order") or 0), 0), forcer)
        if e:
            out.append(e)
    return out


def empreinte_promo(texte: str, regles, reglages) -> str | None:
    """L'empreinte attendue du son d'une scène (même calcul que pour la fabrication) ; None s'il n'y a rien à dire.
    Le robot des vidéos s'en sert pour savoir si le son d'une scène est à jour."""
    prep = preparer(texte, "fr", regles, reglages)
    return prep[1] if prep else None


def texte_lu(genre: str, ligne: dict[str, Any], langue: str = "fr") -> str:
    """Texte prononcé d'après une ligne de la base (pour vérifier qu'il n'a pas changé pendant la fabrication)."""
    if genre == "partie":
        return texte_partie(ligne, langue)
    if genre == "exercice":
        return texte_exercice(ligne, langue)
    if genre in ("phrase", "exemple"):
        return texte_phrase(ligne)
    if genre == "figure":
        return texte_figure(ligne)
    if genre == "promo":
        return str(ligne.get("spoken_text") or "")
    return str(ligne.get("text") or "")


# ---------------------------------------------------------------- Professeurs virtuels (mise à jour n° 15)


@dataclass(frozen=True)
class Professeur:
    id: str
    nom: str
    matiere: str | None
    voix: str | None  # voice_reference_key (None : pas encore de voix)
    actif: bool


def professeurs(lignes: Iterable[dict[str, Any]]) -> list[Professeur]:
    """Lignes de ai_professors → professeurs (nom affiché, matière, voix, actif)."""
    out = []
    for p in lignes:
        voix = str(p.get("voice_reference_key") or "").strip() or None
        out.append(Professeur(id=str(p["id"]), nom=str(p.get("name") or "Professeur"), matiere=p.get("subject_id"), voix=voix, actif=p.get("active") is not False))
    return out


def reglages_du_professeur(reglages: dict[str, Any], voix: str) -> dict[str, Any]:
    """Réglages d'un professeur : sa voix entre dans l'empreinte (deux voix ne partagent jamais un son).

    La voix de M. Beta (m-beta.wav) garde les réglages tels quels : ses sons déjà faits restent valables.
    """
    if voix == FICHIER_REFERENCE:
        return reglages
    return {**reglages, "voix": f"{reglages.get('voix', '')}:{voix}"}


def matieres_des_lecons(lecons: Iterable[dict[str, Any]], themes: Iterable[dict[str, Any]], competences: Iterable[dict[str, Any]]) -> dict[str, str | None]:
    """Leçon → matière (leçon → thème → compétence → matière)."""
    competence_de = {str(t["id"]): t.get("competency_id") for t in themes}
    matiere_de = {str(c["id"]): c.get("subject_id") for c in competences}
    out: dict[str, str | None] = {}
    for l in lecons:
        comp = competence_de.get(str(l.get("theme_id"))) if l.get("theme_id") else None
        out[str(l["id"])] = matiere_de.get(str(comp)) if comp else None
    return out


def professeur_de_la_matiere(profs: Iterable[Professeur], matiere: str | None) -> Professeur | None:
    """Le professeur actif de la matière (un seul par matière)."""
    if not matiere:
        return None
    return next((p for p in profs if p.actif and p.matiere == matiere), None)


def au_nom_de(elements: Iterable[Element], prof: Professeur, voix: str | None = None) -> list[Element]:
    """Les éléments, rattachés au professeur (chemin des phrases, voix de référence : la sienne, ou celle de secours)."""
    return [replace(e, professeur=prof.id, nom_professeur=prof.nom, voix=str(voix or prof.voix)) for e in elements]




def voix_de_secours(profs: Iterable[Professeur]) -> str:
    """Ordre n° 36 : la voix de M. Beta (sa voix de référence si elle est enregistrée, sinon m-beta.wav).

    Un professeur sans voix de référence l'utilise, pour ses 20 phrases comme pour les leçons de sa matière,
    en attendant sa propre voix.
    """
    beta = next((p for p in profs if p.voix and "beta" in p.nom.lower()), None)
    return beta.voix if beta and beta.voix else FICHIER_REFERENCE


def message_voix_de_secours(noms: Iterable[str]) -> str:
    """« professeurs sans voix propre : voix de M. Beta utilisée (Mme Zêta, M. Alpha) » (compte rendu)."""
    liste = ", ".join(noms)
    return f"{MSG_VOIX_SECOURS} ({liste})" if liste else MSG_VOIX_SECOURS


def message_sans_voix(prof: Professeur, sautes: int) -> str:
    """« Mme Zêta : pas encore de voix » (compte rendu)."""
    detail = f" ({sautes} élément(s) sauté(s))" if sautes else ""
    return f"{prof.nom} : pas encore de voix{detail}"


def par_voix(elements: list[Element]) -> list[tuple[str, list[Element]]]:
    """Regroupe les éléments par voix de référence, dans l'ordre de leur première apparition."""
    groupes: dict[str, list[Element]] = {}
    for e in elements:
        groupes.setdefault(e.voix, []).append(e)
    return list(groupes.items())
