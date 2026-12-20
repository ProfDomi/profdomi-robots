"""Synthèse de la voix avec Chatterbox Multilingual (français, voix clonée du professeur virtuel).

Les bibliothèques lourdes (torch, chatterbox) ne sont importées qu'ici, au dernier moment :
les tests et la vérification rapide n'en ont pas besoin.
"""
from __future__ import annotations

import random
import shutil
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .bruit import RAISON_BRUIT, couper_bruits, couper_traine, fin_de_parole_sure, passages_bruyants, reglages_bruit, reparables
from .ecoute import RAISON, juger, reglages_ecoute
from .qualite import Evaluation, avec_bruit, avec_ecoute, avertissements_du_modele, choisir_meilleur, evaluer
from .texte import decouper_texte, decouper_virgules

# Ordre n° 94 : après le dernier essai permis, le morceau garde sa meilleure version (la moins bruitée) et il est
# signalé « à écouter » dans le compte rendu.
RAISON_ESSAIS = "à écouter : {n} essais, la version la moins bruitée est gardée"


@dataclass
class Resultat:
    son: Any
    repris: bool  # au moins un morceau refait (fin de phrase reprise)
    douteux: bool  # fin de phrase restée douteuse : à écouter
    raisons: tuple[str, ...] = ()  # pourquoi c'est douteux
    taux: float | None = None  # ordre n° 47 : le plus grand taux d'erreur à l'écoute parmi les morceaux
    entendu: str = ""  # ce que l'écoute a entendu (morceaux mis bout à bout)
    coupes: int = 0  # ordre n° 94 : bruits coupés entre deux mots, sans nouvelle synthèse
    morceaux: int = 1  # ordre n° 94 : nombre de morceaux fabriqués (long texte découpé phrase par phrase)
    essais: int = 0  # ordre n° 94 : synthèses faites (tous morceaux)


class Synthetiseur:
    def __init__(self, reglages: dict[str, Any], reference: Path | None, ecouteur: Any = None) -> None:
        import numpy as np  # noqa: F401  (vérifie l'installation)
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        self.reglages = reglages
        # Ordre n° 47 : l'écoute (faster-whisper), ou None si elle est éteinte.
        self.ecouteur = ecouteur
        self.reglages_e = reglages_ecoute(reglages)
        torch.set_num_threads(max(1, torch.get_num_threads()))
        debut = time.monotonic()
        self.modele = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
        self.sr = int(self.modele.sr)
        # La voix de référence est analysée une seule fois pour toutes les phrases.
        if reference is not None:
            self.modele.prepare_conditionals(str(reference), exaggeration=float(reglages["exaggeration"]))
        self.chargement_s = time.monotonic() - debut

    def changer_voix(self, reference: Path) -> None:
        """Passe à la voix d'un autre professeur, sans recharger le modèle."""
        self.modele.prepare_conditionals(str(reference), exaggeration=float(self.reglages["exaggeration"]))

    def _graine(self, graine: int) -> None:
        import numpy as np
        import torch

        random.seed(graine)
        np.random.seed(graine)
        torch.manual_seed(graine)

    def _synth(self, texte: str, graine: int):
        """Un essai : (son, avertissements du modèle). Ordre n° 49 : dans la langue du morceau en cours (`self.langue_en_cours`)."""
        import numpy as np

        r = self.reglages
        langue = getattr(self, "langue_en_cours", None)
        self._graine(graine)
        with avertissements_du_modele() as messages:
            wav = self.modele.generate(
                texte,
                language_id=str(langue or r.get("langue", "fr")),
                exaggeration=float(r["exaggeration"]),
                cfg_weight=float(r["cfg_weight"]),
                temperature=float(r.get("temperature", 0.8)),
            )
        return wav.squeeze(0).numpy().astype(np.float32), list(messages)

    def _evaluer(self, texte: str, son, messages: list[str], reprise: dict[str, Any], langue: str) -> Evaluation:
        """Fins de phrases et durée, puis (ordre n° 47) l'écoute : le son dit-il bien le texte ?
        Ordre n° 90 : l'écoute donne aussi les bornes des mots (word_timestamps=True) : fin de la parole (traîne)
        et passages de bruit (sans mot, avec de l'énergie), jugés sur le son déjà coupé après le dernier mot."""
        ev = evaluer(len(texte), len(son) / self.sr, messages, reprise)
        ecouteur = getattr(self, "ecouteur", None)
        if ecouteur is None:
            return ev
        if hasattr(ecouteur, "transcrire_mots"):
            entendu, bornes = ecouteur.transcrire_mots(son, self.sr, langue)
        else:
            entendu, bornes = ecouteur.transcrire(son, self.sr, langue), []
        j = juger(texte, entendu, getattr(self, "reglages_e", None) or reglages_ecoute(self.reglages), langue)
        ev = avec_ecoute(ev, j.taux, j.douteux, entendu, RAISON)
        if not bornes:
            return ev
        rb = reglages_bruit(self.reglages)
        # Retouche : on ne coupe que si le dernier mot entendu est le dernier mot du texte ; sinon (fin None), rien
        # n'est coupé et le bruit est jugé sur le son tel quel.
        fin = fin_de_parole_sure(texte, bornes, langue)
        return avec_bruit(ev, fin, passages_bruyants(couper_traine(son, self.sr, fin, rb), self.sr, bornes, rb, fin), RAISON_BRUIT, bornes)

    def _reparer(self, texte: str, son, messages: list[str], ev: Evaluation, reprise: dict[str, Any], langue: str):
        """Ordre n° 94 : un morceau douteux seulement à cause d'un bruit entre deux mots : le bruit est remplacé par
        250 ms de silence (fondus de 20 ms), puis le son est réécouté. Renvoie (son, évaluation, coupé ?).
        On ne coupe pas (il faudra refaire) si le bruit est au milieu d'un mot (ou avant le premier, après le
        dernier), si le morceau est douteux pour une autre raison, ou si la réécoute ne retrouve plus le texte."""
        if not ev.douteux or not ev.bruits or set(ev.raisons) - {RAISON_BRUIT}:
            return son, ev, False
        a_couper = reparables(ev.bruits, ev.mots)
        if not a_couper:
            return son, ev, False
        repare = couper_bruits(son, self.sr, a_couper, reglages_bruit(self.reglages))
        ev2 = self._evaluer(texte, repare, messages, reprise, langue)
        if ev2.douteux and (set(ev2.raisons) - {RAISON_BRUIT} or ev2.bruit_s >= ev.bruit_s):
            return son, ev, False  # la réécoute ne retrouve plus le texte, ou rien n'est mieux : on refera
        self.coupes = getattr(self, "coupes", 0) + 1
        return repare, ev2, True

    def _morceau(self, texte: str, graine: int, langue: str = "fr"):
        """Fabrique un morceau ; le reprend s'il semble coupé ou si l'écoute ne retrouve pas le texte.
        Ordre n° 94 : un bruit entre deux mots est d'abord coupé (sans nouvelle synthèse) ; `essais_max` (3) synthèses
        au plus par morceau, la dernière découpée aux virgules s'il y en a ; ensuite, la version la moins bruitée est
        gardée et notée « à écouter ».
        Renvoie (son, repris, douteux) ; l'évaluation du meilleur essai est gardée dans `self.derniere_evaluation`."""
        import numpy as np

        reprise = dict(self.reglages.get("reprise", {}))
        self.langue_en_cours = langue  # ordre n° 49 : la langue de Chatterbox pour ce morceau
        maxi = max(1, min(int(reprise.get("essais_max", 3)), 1 + int(reprise.get("nouveaux_essais", 2))))
        parties = decouper_virgules(texte)
        essais = []
        for k in range(maxi):
            if k and k == maxi - 1 and len(parties) > 1:
                # Dernier essai permis : plus court, aux virgules.
                pause = np.zeros(int(self.sr * 0.12), dtype=np.float32)
                sons, messages = [], []
                for i, p in enumerate(parties):
                    s, m = self._synth(p, graine)
                    sons += ([pause] if i else []) + [s]
                    messages += m
                son = np.concatenate(sons)
            else:
                son, messages = self._synth(texte, graine + k)
            ev = self._evaluer(texte, son, messages, reprise, langue)
            son, ev, _ = self._reparer(texte, son, messages, ev, reprise, langue)
            essais.append((ev, son))
            if not ev.douteux:
                break
        self.essais_faits = getattr(self, "essais_faits", 0) + len(essais)
        ev, son = choisir_meilleur(essais)
        if ev.douteux and len(essais) >= maxi:
            ev = replace(ev, raisons=ev.raisons + (RAISON_ESSAIS.format(n=len(essais)),))
        # Ordre n° 90 : la traîne (souffle, ronflement) est coupée 200 ms après le dernier mot reconnu, avec un fondu,
        # seulement si ce mot est le dernier mot du texte (fin_parole None sinon : rien n'est coupé).
        son = couper_traine(son, self.sr, ev.fin_parole, reglages_bruit(self.reglages))
        # Un petit silence en fin de morceau pour ne jamais couper la dernière syllabe.
        fin = np.zeros(int(self.sr * int(reprise.get("silence_fin_ms", 150)) / 1000), dtype=np.float32)
        self.derniere_evaluation = ev
        return np.concatenate([son, fin]), len(essais) > 1, ev.douteux

    def generer(self, texte_normalise: str, langue: str = "fr") -> Resultat:
        """Son (tableau numpy float32 mono) d'un texte normalisé, avec le bilan des reprises et de l'écoute."""
        import numpy as np

        r = self.reglages
        pause = np.zeros(int(self.sr * int(r.get("pause_entre_morceaux_ms", 250)) / 1000), dtype=np.float32)
        parties, repris, douteux = [], False, False
        raisons: list[str] = []
        taux: float | None = None
        entendus: list[str] = []
        self.coupes = self.essais_faits = 0
        morceaux = decouper_texte(texte_normalise, r)  # ordre n° 94 : un long texte, phrase par phrase
        for i, morceau in enumerate(morceaux):
            son, rep, dout = self._morceau(morceau, int(r.get("graine", 0)), langue)
            ev = self.derniere_evaluation
            repris, douteux = repris or rep, douteux or dout
            raisons += [x for x in ev.raisons if x not in raisons]
            if ev.taux is not None:
                taux = ev.taux if taux is None else max(taux, ev.taux)
            if ev.entendu:
                entendus.append(ev.entendu)
            if i:
                parties.append(pause)
            parties.append(son)
        son = np.concatenate(parties) if parties else np.zeros(0, dtype=np.float32)
        return Resultat(son=son, repris=repris, douteux=douteux, raisons=tuple(raisons), taux=taux, entendu=" ".join(entendus),
                        coupes=self.coupes, morceaux=len(morceaux), essais=self.essais_faits)

    def generer_morceaux(self, morceaux, pauses=None) -> Resultat:
        """Ordre n° 49 : chaque morceau de langue est fabriqué dans sa langue (même voix), puis assemblé en un seul son,
        avec une courte pause (`pause_langues_ms`, 120 ms) et des fondus très courts pour éviter les clics.
        Ordre n° 98 : `pauses` (ms), la pause avant chaque morceau (texte d'étude : 0,6 s entre deux paragraphes)."""
        import numpy as np

        if pauses is not None:
            paires = [(m, int(p)) for m, p in zip(morceaux, pauses) if m[0]]
            morceaux, pauses = [m for m, _ in paires], [p for _, p in paires]
        morceaux = [(t, l) for t, l in morceaux if t]
        if len(morceaux) == 1:
            return self.generer(morceaux[0][0], morceaux[0][1])
        r = self.reglages
        pause = np.zeros(int(self.sr * int(r.get("pause_langues_ms", 120)) / 1000), dtype=np.float32)
        sons, repris, douteux, raisons, taux, entendus = [], False, False, [], None, []
        coupes = nb = essais = 0
        for i, (texte, langue) in enumerate(morceaux):
            res = self.generer(texte, langue)
            coupes, nb, essais = coupes + res.coupes, nb + res.morceaux, essais + res.essais
            repris, douteux = repris or res.repris, douteux or res.douteux
            raisons += [x for x in res.raisons if x not in raisons]
            if res.taux is not None:
                taux = res.taux if taux is None else max(taux, res.taux)
            if res.entendu:
                entendus.append(res.entendu)
            if i:
                sons.append(pause if pauses is None else np.zeros(int(self.sr * pauses[i] / 1000), dtype=np.float32))
            sons.append(fondu(res.son, self.sr))
        return Resultat(son=np.concatenate(sons) if sons else np.zeros(0, dtype=np.float32), repris=repris, douteux=douteux, raisons=tuple(raisons), taux=taux,
                        entendu=" ".join(entendus), coupes=coupes, morceaux=nb, essais=essais)


def fondu(son, sr: int, ms: int = 8):
    """Fondus d'entrée et de sortie très courts (sans clic à l'assemblage)."""
    import numpy as np

    x = np.asarray(son, dtype=np.float32).copy()
    n = min(len(x) // 2, int(sr * ms / 1000))
    if n > 0:
        rampe = np.linspace(0.0, 1.0, n, dtype=np.float32)
        x[:n] *= rampe
        x[-n:] *= rampe[::-1]
    return x


def en_mp3(son, sr: int, sortie: Path, kbps: int = 48, frequence: int = 24000) -> bytes:
    """Encode en MP3 mono (24 kHz, 48 kbit/s par défaut).

    Utilise lameenc (petite bibliothèque, gardée en cache) ; ffmpeg seulement en secours
    ou si la fréquence doit être changée.
    """
    import numpy as np

    sortie.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(np.asarray(son, dtype=np.float32), -1.0, 1.0) * 32767).astype("<i2").tobytes()
    try:
        if sr != frequence:
            raise ImportError("rééchantillonnage nécessaire")
        import lameenc

        enc = lameenc.Encoder()
        enc.set_bit_rate(kbps)
        enc.set_in_sample_rate(sr)
        enc.set_channels(1)
        enc.set_quality(2)
        donnees = bytes(enc.encode(pcm) + enc.flush())
        sortie.write_bytes(donnees)
        return donnees
    except ImportError:
        if not shutil.which("ffmpeg"):
            raise RuntimeError("Ni lameenc ni ffmpeg ne sont disponibles pour fabriquer le MP3.")
        commande = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0",
            "-ac", "1", "-ar", str(frequence), "-codec:a", "libmp3lame", "-b:a", f"{kbps}k",
            str(sortie),
        ]
        subprocess.run(commande, input=pcm, check=True)
        return sortie.read_bytes()
