"""Ordre de la classe, porté de la classe du site (classroomSequence) — ordre n° 41.

Titre → objectifs → situation → consigne → pause « consigne » → pour chaque partie (ordre du plan) :
titre de la partie → phrases (avec images et textes d'étude à leur place) → exemples → sous-parties → exercices placés après elle (énoncé puis pause)
→ exercices de fin de leçon → fin. Le fichier `video/tests/sequence_exemple.json` est vérifié par
Vitest (site) ET par pytest (ici) : les deux ordres sont identiques.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from voix.mbeta.texte import sans_mise_en_forme

ORDINAUX = ["Première", "Deuxième", "Troisième", "Quatrième", "Cinquième", "Sixième", "Septième", "Huitième", "Neuvième", "Dixième"]
ROMAINS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
EXERCICES = {"application": "Exercice d'application", "entrainement": "Exercice d'entraînement", "prononciation": "Exercice de prononciation"}
# Ordre n° 49 : compréhension orale, la consigne n'est pas écrite (comme au tableau).
ECOUTE_BIEN = "Écoute bien (exercice à l’écoute)"  # la police Kalam n’a pas l’émoji 🎧


@dataclass
class Etape:
    kind: str  # sheet, pause, section, sentence, example, exercise, end ; ordre n° 53 : figure ; n° 54 : trace ; n° 98 : texte
    id: str
    text: str = ""
    key: str | None = None
    section_id: str | None = None
    reason: str | None = None  # pause : consigne / exercise
    essential: bool = False
    part: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def _ordre(x: dict[str, Any]) -> tuple[int, str]:
    return (int(x.get("sort_order") or 0), str(x.get("id") or ""))


def _romain(code: str) -> int | None:
    c = (code or "").upper()
    if not c or any(x not in ROMAINS for x in c):
        return None
    total = 0
    for i, ch in enumerate(c):
        v, suivant = ROMAINS[ch], ROMAINS.get(c[i + 1], 0) if i + 1 < len(c) else 0
        total += -v if suivant > v else v
    return total


def _speciale(s: dict[str, Any]) -> str | None:
    if s.get("parent_id") is not None or s.get("level") != 1:
        return None
    return {"INTRO": "intro", "CONCL": "concl"}.get(s.get("code") or "")


def titre_partie(s: dict[str, Any]) -> str:
    """Titre de partie tel que le professeur virtuel le dit (spokenSectionTitle)."""
    k = _speciale(s)
    if k == "intro":
        return "Introduction"
    if k == "concl":
        return "Conclusion"
    titre = (s.get("title") or "").strip()
    if s.get("parent_id") is None and s.get("level") == 1:
        n = _romain(s.get("code") or "")
        debut = f"{ORDINAUX[n - 1]} partie" if n and n <= len(ORDINAUX) else f"Partie {s.get('code') or ''}".strip()
        return f"{debut} : {titre}" if titre else debut
    return f"{s['code']}. {titre}" if s.get("code") else titre


def arbre(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """buildSectionTree : enfants par sort_order ; introduction en premier, conclusion en dernier."""
    noeuds = {s["id"]: {"section": s, "children": []} for s in sections}
    racines = []
    for n in noeuds.values():
        p = n["section"].get("parent_id")
        parent = noeuds.get(p) if p and p != n["section"]["id"] else None
        (parent["children"] if parent else racines).append(n)

    def trier(liste: list[dict[str, Any]]) -> list[dict[str, Any]]:
        liste.sort(key=lambda n: _ordre(n["section"]))
        for n in liste:
            trier(n["children"])
        return liste

    racines = trier(racines)
    intro = [n for n in racines if _speciale(n["section"]) == "intro"]
    concl = [n for n in racines if _speciale(n["section"]) == "concl"]
    return intro + [n for n in racines if not _speciale(n["section"])] + concl


def _pret(x: dict[str, Any] | None) -> str | None:
    return x.get("audio_key") if x and x.get("audio_key") and x.get("audio_text_hash") else None


def texte_figure(f: dict[str, Any]) -> str:
    """Ordre n° 53 : ce que lit la voix pour une image — la description, sinon la légende."""
    return str(f.get("spoken_text") or "").strip() or str(f.get("caption") or "").strip()


def _figure(f: dict[str, Any], sid: str) -> list[Etape]:
    """Une image : une étape. Ordre n° 54 : un tracé, une étape par étape du tracé, avec son son (step_audio[i])."""
    if f.get("kind") == "trace":
        spec = f.get("spec") if isinstance(f.get("spec"), dict) else {}
        sons = f.get("step_audio") if isinstance(f.get("step_audio"), list) else []
        out = []
        for i, e in enumerate(spec.get("etapes") or []):
            son = sons[i] if i < len(sons) and isinstance(sons[i], dict) else {}
            cle = son.get("key") if son.get("key") and son.get("hash") else None
            out.append(Etape("trace", f"{f['id']}-{i}", str(e.get("dit") or ""), cle, section_id=sid, meta={"spec": spec, "etape": i, "caption": f.get("caption")}))
        return out
    return [Etape("figure", f["id"], texte_figure(f), _pret(f), section_id=sid, meta={"image_key": f.get("image_key"), "caption": f.get("caption"), "source": f.get("source")})]


# Ordre n° 98 : ce que dit le professeur avant un texte d'étude (même texte que le site : READ_INTRO).
LISEZ = "Lisez attentivement le texte."


def _texte(t: dict[str, Any], sid: str) -> list[Etape]:
    """Ordre n° 98 : un texte d'étude, une étape (comme le site) ; son son seulement si la lecture est demandée."""
    cle = _pret(t) if t.get("read_aloud") is True else None
    return [Etape("texte", t["id"], LISEZ, cle, section_id=sid, meta={"texte": t})]


def _place(x: dict[str, Any], sid: str) -> list[Etape]:
    return _texte(x, sid) if x.get("_texte") else _figure(x, sid)


def sequence(entree: dict[str, Any]) -> list[Etape]:
    """L'ordre complet de lecture de la classe."""
    etapes: list[Etape] = []
    clips = entree.get("clips") or []
    clip = lambda part: _pret(next((c for c in clips if c.get("part") == part), None))  # noqa: E731
    l = entree["lesson"]
    titre = l["title"] if l.get("number") is None else f"Leçon {l['number']} : {l['title']}"
    etapes.append(Etape("sheet", "fiche-titre", titre, clip("titre"), part="titre"))

    def fiche(part: str, prefixe: str, brut: str) -> None:
        valeur = sans_mise_en_forme(brut)
        etapes.append(Etape("sheet", f"fiche-{part}", f"{prefixe} {valeur}", clip(part), part=part))

    if (l.get("objectives") or "").strip():
        fiche("objectifs", "Objectifs de la leçon.", l["objectives"].strip())
    if (l.get("learning_situation") or "").strip():
        fiche("situation", "Situation d’apprentissage.", l["learning_situation"].strip())
    if (l.get("situation_instruction") or "").strip():
        fiche("consigne", "Consigne.", l["situation_instruction"].strip())
        etapes.append(Etape("pause", "pause-consigne", reason="consigne"))

    sections = entree.get("sections") or []
    connues = {s["id"] for s in sections}
    apres: dict[str, list[dict[str, Any]]] = {}
    fin: list[dict[str, Any]] = []
    for x in sorted(entree.get("exercises") or [], key=_ordre):
        if x.get("after_section_id") and x["after_section_id"] in connues:
            apres.setdefault(x["after_section_id"], []).append(x)
        else:
            fin.append(x)

    def exercice(x: dict[str, Any], sid: str | None) -> None:
        enonce = ECOUTE_BIEN if x.get("audio_only") else sans_mise_en_forme(x.get("statement") or "")
        label = EXERCICES.get(x.get("type") or "", "Exercice")
        etapes.append(Etape("exercise", x["id"], f"{label}. {enonce}", _pret(x), section_id=sid))
        etapes.append(Etape("pause", f"pause-{x['id']}", section_id=sid, reason="exercise"))

    def visiter(n: dict[str, Any]) -> None:
        s = n["section"]
        etapes.append(Etape("section", s["id"], titre_partie(s), _pret(s), section_id=s["id"]))
        phrases = sorted((y for y in entree.get("sentences") or [] if y.get("section_id") == s["id"]), key=_ordre)
        # Ordre n° 53 : une image se place après la dernière phrase de rang inférieur ou égal au sien.
        # Ordre n° 98 : un texte d'étude se place comme une image (même échelle de rang, comme interleaveParts du site).
        textes = [{**y, "_texte": True} for y in entree.get("texts") or [] if y.get("section_id") == s["id"]]
        figures = sorted([y for y in entree.get("figures") or [] if y.get("section_id") == s["id"]] + textes, key=_ordre)
        k = 0
        for x in phrases:
            while k < len(figures) and int(figures[k].get("sort_order") or 0) < int(x.get("sort_order") or 0):
                etapes.extend(_place(figures[k], s["id"]))
                k += 1
            etapes.append(Etape("sentence", x["id"], sans_mise_en_forme(x.get("text") or ""), _pret(x), section_id=s["id"], essential=bool(x.get("is_essential"))))
        for f in figures[k:]:
            etapes.extend(_place(f, s["id"]))
        for x in sorted((y for y in entree.get("examples") or [] if y.get("section_id") == s["id"]), key=_ordre):
            etapes.append(Etape("example", x["id"], f"Exemple : {sans_mise_en_forme(x.get('text') or '')}", _pret(x), section_id=s["id"]))
        for c in n["children"]:
            visiter(c)
        for x in apres.get(s["id"], []):
            exercice(x, s["id"])

    for n in arbre(sections):
        visiter(n)
    for x in fin:
        exercice(x, None)
    etapes.append(Etape("end", "fin"))
    return etapes


def resume(etapes: list[Etape]) -> list[dict[str, Any]]:
    """Forme comparée par les tests (la même que celle produite côté site)."""
    return [{"kind": e.kind, "id": e.id, "text": e.text, "key": e.key} for e in etapes]
