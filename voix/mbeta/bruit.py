"""Ordre n° 90 — bruits de la voix (ronflements, souffles) et traîne après le dernier mot.

Chatterbox ajoute parfois, après la phrase ou entre deux mots, un souffle ou un ronflement : un passage sans mot
mais avec de l'énergie. L'écoute (faster-whisper, word_timestamps=True) donne le début et la fin de chaque mot reconnu :
- la traîne : le son est coupé `traine_apres_ms` (200 ms) après la fin du dernier mot, avec un fondu ;
- le bruit : un passage de plus de `bruit_duree_min_s` (0,6 s) sans mot reconnu, dont l'énergie dépasse nettement
  le silence, rend le morceau douteux (raison « bruit ») ; il est alors repris comme les autres douteux.

Ordre n° 94 : un bruit entre deux mots est coupé (250 ms de silence, fondus de 20 ms) puis le son est réécouté,
au lieu d'être refait ; une respiration (moins de 0,8 s, sous −35 dB, entre deux mots) n'est pas un bruit.

Réglages : section « ecoute » (bruit_*) et section « reprise » (traine_*) de reglages.json, hors de l'empreinte :
les sons déjà faits ne sont pas refaits d'office. Fonctions sans réseau (numpy seulement), testées par pytest.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

RAISON_BRUIT = "bruit"

DEFAUTS_BRUIT: dict[str, Any] = {
    "bruit_actif": True,
    "bruit_duree_min_s": 0.6,
    # Un passage est « bruyant » au-dessus du plus grand de ces deux seuils (dB par rapport au maximum numérique) :
    "bruit_seuil_dbfs": -45.0,  # un seuil fixe (le vrai silence de Chatterbox est bien plus bas)
    "bruit_au_dessus_silence_db": 15.0,  # ou tant de dB au-dessus du silence mesuré dans le son lui-même
    "bruit_silence_max_dbfs": -55.0,  # le silence mesuré ne compte jamais plus haut (son sans vrai silence)
    "bruit_fenetre_ms": 20,
    "bruit_trou_max_ms": 100,  # deux bouts de bruit séparés par moins que cela ne font qu'un passage
    "bruit_marge_mot_ms": 120,  # les bornes des mots données par l'écoute sont approximatives
    # Ordre n° 94 : une respiration (passage court et faible entre deux mots) n'est pas un bruit.
    "bruit_respiration_max_s": 0.8,
    "bruit_respiration_max_dbfs": -35.0,
    # Ordre n° 94 : un bruit entre deux mots est remplacé par un court silence, avec des fondus, au lieu de tout refaire.
    "bruit_coupe_silence_ms": 250,
    "bruit_coupe_fondu_ms": 20,
}
DEFAUTS_TRAINE: dict[str, Any] = {"traine_apres_ms": 200, "traine_fondu_ms": 40}


def _vrai(v: Any) -> bool:
    return v is True or str(v).strip().lower() in ("true", "oui", "1")


def reglages_bruit(reglages: dict[str, Any]) -> dict[str, Any]:
    """Les réglages du bruit (section « ecoute ») et de la traîne (section « reprise »), avec les valeurs par défaut."""
    ecoute = {k: v for k, v in dict(reglages.get("ecoute", {}) or {}).items() if str(k).startswith("bruit_")}
    reprise = {k: v for k, v in dict(reglages.get("reprise", {}) or {}).items() if str(k).startswith("traine_")}
    r = {**DEFAUTS_BRUIT, **DEFAUTS_TRAINE, **ecoute, **reprise}
    r["bruit_actif"] = _vrai(r["bruit_actif"])
    for k in ("bruit_duree_min_s", "bruit_seuil_dbfs", "bruit_au_dessus_silence_db", "bruit_silence_max_dbfs", "bruit_respiration_max_s",
              "bruit_respiration_max_dbfs"):
        r[k] = float(r[k])
    for k in ("bruit_fenetre_ms", "bruit_trou_max_ms", "bruit_marge_mot_ms", "traine_apres_ms", "traine_fondu_ms", "bruit_coupe_silence_ms",
              "bruit_coupe_fondu_ms"):
        r[k] = int(r[k])
    return r


# (début, fin) en secondes, et le mot entendu (troisième élément, facultatif).
Mot = tuple  # (float, float) | (float, float, str)


@dataclass(frozen=True)
class Passage:
    debut: float
    fin: float
    niveau_db: float  # énergie moyenne du passage (dBFS)
    en_fin: bool = False  # après le dernier mot du texte (retrouvé par l'écoute) : bruit en fin de son

    @property
    def duree(self) -> float:
        return self.fin - self.debut

    def texte(self) -> str:
        """« bruit de 1,2 s à 3,4 s (−28 dB) » : des nombres seulement (journal public)."""
        f = lambda x: f"{x:.1f}".replace(".", ",")  # noqa: E731
        ou = " en fin de son" if self.en_fin else ""
        return f"bruit{ou} de {f(self.duree)} s à {f(self.debut)} s ({self.niveau_db:.0f} dB)".replace("-", "−")


def energies_db(son: Any, sr: int, fenetre_ms: int = 20):
    """L'énergie (RMS, en dBFS) de chaque fenêtre ; −120 pour un silence numérique."""
    import numpy as np

    x = np.asarray(son, dtype=np.float32)
    n = max(1, int(sr * fenetre_ms / 1000))
    k = len(x) // n
    if k == 0:
        return np.zeros(0, dtype=np.float32)
    rms = np.sqrt(np.mean(np.square(x[: k * n].reshape(k, n), dtype=np.float64), axis=1))
    return (20 * np.log10(np.maximum(rms, 1e-6))).astype(np.float32)


def seuil_bruit(db: Any, r: dict[str, Any]) -> float:
    """Le seuil du son : le plus grand du seuil fixe et du silence + l'écart. Le silence est mesuré dans le son
    (2e centile des fenêtres : les vrais silences, même si le bruit est long), sans dépasser `bruit_silence_max_dbfs`
    (un son sans vrai silence : la parole elle-même ne sert jamais de « silence »)."""
    import numpy as np

    if len(db) == 0:
        return float(r["bruit_seuil_dbfs"])
    plancher = min(float(np.percentile(db, 2)), float(r["bruit_silence_max_dbfs"]))
    return max(float(r["bruit_seuil_dbfs"]), plancher + float(r["bruit_au_dessus_silence_db"]))


def fin_de_parole(mots: Iterable[Mot]) -> float | None:
    """La fin du dernier mot reconnu (secondes), ou None si l'écoute n'a reconnu aucun mot."""
    fins = [float(m[1]) for m in mots]
    return max(fins) if fins else None


def dernier_mot_retrouve(texte: str, mots: Iterable[Mot], langue: str = "fr") -> bool:
    """Le dernier mot reconnu est-il le dernier mot du texte ? Comparaison après la normalisation de l'écoute
    (`ecoute.mots` : minuscules, sans accents ni ponctuation, nombres en lettres des deux côtés : « 1945 » entendu
    en chiffres correspond à « mille neuf cent quarante-cinq »)."""
    from .ecoute import mots as normaliser

    attendu = normaliser(texte or "", langue)
    if not attendu:
        return False
    for m in sorted(mots, key=lambda m: float(m[1]), reverse=True):  # du dernier mot entendu vers le début
        entendu = normaliser(str(m[2]) if len(m) > 2 else "", langue)
        if entendu:  # un « mot » fait seulement de ponctuation est sauté
            return entendu[-1] == attendu[-1]
    return False


def fin_de_parole_sure(texte: str, mots: Iterable[Mot], langue: str = "fr") -> float | None:
    """Ordre n° 90 (retouche) : la fin du dernier mot, seulement si c'est bien le dernier mot du texte ; sinon None
    (rien n'est coupé, et le bruit est jugé sur le son tel quel)."""
    mots = list(mots)
    return fin_de_parole(mots) if dernier_mot_retrouve(texte, mots, langue) else None


def passages_bruyants(son: Any, sr: int, mots: Iterable[Mot], r: dict[str, Any], fin_sure: float | None = None) -> list[Passage]:
    """Les passages de plus de `bruit_duree_min_s` sans mot reconnu mais au-dessus du seuil d'énergie.

    Sans aucun mot reconnu, on ne juge pas (l'écoute a échoué : le taux d'erreur s'en charge).
    `fin_sure` (fin_de_parole_sure) : un passage qui commence après elle est marqué « en fin de son » ;
    sans elle (dernier mot du texte non retrouvé), aucun passage n'est placé en fin de son."""
    import numpy as np

    mots = [(float(m[0]), float(m[1])) for m in mots]
    if not mots or not r.get("bruit_actif", True):
        return []
    fen = int(r["bruit_fenetre_ms"])
    db = energies_db(son, sr, fen)
    if len(db) == 0:
        return []
    pas = fen / 1000
    centres = (np.arange(len(db)) + 0.5) * pas
    marge = int(r["bruit_marge_mot_ms"]) / 1000
    couvert = np.zeros(len(db), dtype=bool)
    for d, f in mots:
        couvert |= (centres >= d - marge) & (centres <= f + marge)
    bruyant = (db > seuil_bruit(db, r)) & ~couvert
    # Des bouts de bruit séparés par un court trou (sans mot) ne font qu'un passage.
    trou = max(0, int(round(int(r["bruit_trou_max_ms"]) / fen)))
    idx = np.flatnonzero(bruyant)
    passages: list[Passage] = []
    if not len(idx):
        return passages
    debut = prec = int(idx[0])
    for i in [int(x) for x in idx[1:]] + [None]:  # type: ignore[list-item]
        if i is not None and i - prec - 1 <= trou and not couvert[prec + 1 : i].any():
            prec = i
            continue
        a, b = debut * pas, (prec + 1) * pas
        if b - a > float(r["bruit_duree_min_s"]):
            niveau = float(np.mean(db[debut : prec + 1][bruyant[debut : prec + 1]]))
            p = Passage(round(a, 3), round(b, 3), round(niveau, 1), fin_sure is not None and a >= fin_sure)
            if not respiration(p, mots, r):
                passages.append(p)
        if i is not None:
            debut = prec = i
    return passages


def entre_deux_mots(p: Passage, mots: Iterable[Mot]) -> bool:
    """Ordre n° 94 : le passage est-il entre deux mots reconnus (un mot fini avant lui, un mot commencé après lui,
    aucun mot à cheval sur lui) ? Sinon (avant le premier mot, après le dernier, ou à cheval sur un mot : « au milieu
    d'un mot »), on ne peut pas le couper sans abîmer la parole."""
    bornes = [(float(m[0]), float(m[1])) for m in mots]
    avant = any(f <= p.debut for _, f in bornes)
    apres = any(d >= p.fin for d, _ in bornes)
    a_cheval = any(d < p.fin and f > p.debut for d, f in bornes)
    return avant and apres and not a_cheval


def respiration(p: Passage, mots: Iterable[Mot], r: dict[str, Any]) -> bool:
    """Ordre n° 94 : une respiration entre deux mots (moins de `bruit_respiration_max_s`, sous
    `bruit_respiration_max_dbfs`) n'est pas comptée comme un bruit."""
    return (p.duree < float(r.get("bruit_respiration_max_s", 0.8)) and p.niveau_db < float(r.get("bruit_respiration_max_dbfs", -35.0))
            and entre_deux_mots(p, mots))


def reparables(passages: Iterable[Passage], mots: Iterable[Mot]) -> list[Passage]:
    """Les passages qu'on peut couper (entre deux mots) ; une liste vide si l'un d'eux ne le peut pas."""
    mots = list(mots)
    passages = list(passages)
    if not passages or not all(not p.en_fin and entre_deux_mots(p, mots) for p in passages):
        return []
    return passages


def couper_bruits(son: Any, sr: int, passages: Iterable[Passage], r: dict[str, Any]):
    """Ordre n° 94 : chaque passage est remplacé par `bruit_coupe_silence_ms` (250 ms) de silence, avec un fondu de
    sortie avant et un fondu d'entrée après (`bruit_coupe_fondu_ms`, 20 ms) : pas de clic, pas de nouvelle synthèse."""
    import numpy as np

    x = np.asarray(son, dtype=np.float32)
    silence = np.zeros(int(sr * int(r.get("bruit_coupe_silence_ms", 250)) / 1000), dtype=np.float32)
    m = int(sr * int(r.get("bruit_coupe_fondu_ms", 20)) / 1000)
    for p in sorted(passages, key=lambda p: p.debut, reverse=True):  # de la fin vers le début : les temps restent justes
        a, b = max(0, int(round(p.debut * sr))), min(len(x), int(round(p.fin * sr)))
        if b <= a:
            continue
        avant, apres = x[:a].copy(), x[b:].copy()
        k = min(m, len(avant))
        if k:
            avant[-k:] *= np.linspace(1.0, 0.0, k, dtype=np.float32)
        k = min(m, len(apres))
        if k:
            apres[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)
        x = np.concatenate([avant, silence, apres])
    return x


def couper_traine(son: Any, sr: int, fin_parole: float | None, r: dict[str, Any]):
    """Coupe le son `traine_apres_ms` après la fin du dernier mot, avec un fondu de `traine_fondu_ms`.
    Rien ne change si l'écoute n'a reconnu aucun mot, ou si le son finit déjà avant."""
    import numpy as np

    x = np.asarray(son, dtype=np.float32)
    if fin_parole is None:
        return x
    n = int(round((float(fin_parole) + int(r["traine_apres_ms"]) / 1000) * sr))
    if n <= 0 or n >= len(x):
        return x
    out = x[:n].copy()
    m = min(len(out), int(sr * int(r["traine_fondu_ms"]) / 1000))
    if m > 0:
        out[-m:] *= np.linspace(1.0, 0.0, m, dtype=np.float32)
    return out
