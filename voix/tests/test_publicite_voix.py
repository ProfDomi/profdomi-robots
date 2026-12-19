"""Ordre n° 92 — la voix de M. Beta fabrique aussi les sons des scènes publicitaires (promo_scenes, voice = 'mbeta')
des vidéos `en_attente`, en priorité, avec les mêmes contrôles ; le son va dans publicite/sons/<scène>.mp3."""
from dataclasses import dataclass
from pathlib import Path

import generer
import mbeta.synthese as synthese
from mbeta.rapport import Bilan
from mbeta.selection import (
    BUCKET_PUBLICITE, BUCKET_SONS, FICHIER_REFERENCE, Element, chemin_promo, elements_promo, empreinte_promo, preparer,
    reglages_du_professeur, trier,
)
from mbeta.texte import charger_regles, charger_reglages

REGLES = charger_regles()
REGLAGES = charger_reglages()
TEXTE = "Avec ProfDomi, révisez chaque soir avec votre professeur virtuel."


def videos():
    return [{"id": "v1", "status": "en_attente"}, {"id": "v2", "status": "brouillon"}, {"id": "v3", "status": "prete"}]


def scene(ident, video="v1", voice="mbeta", texte=TEXTE, **kw):
    return {"id": ident, "video_id": video, "sort_order": kw.pop("sort_order", 1), "voice": voice, "spoken_text": texte,
            "audio_key": kw.pop("audio_key", None), "audio_text_hash": kw.pop("audio_text_hash", None), **kw}


def test_seulement_mbeta_des_videos_en_attente_et_sons_pas_a_jour():
    a_jour = empreinte_promo(TEXTE, REGLES, REGLAGES)
    scenes = [
        scene("s1"),
        scene("s2", voice="enregistrement"),
        scene("s3", voice="aucune"),
        scene("s4", video="v2"),
        scene("s5", video="v3"),
        scene("s6", audio_key="sons/s6.mp3", audio_text_hash=a_jour),  # déjà à jour
        scene("s7", audio_key="sons/s7.mp3", audio_text_hash="ancienne"),  # texte changé
        scene("s8", texte="   "),  # rien à dire
    ]
    els = elements_promo(videos(), scenes, REGLES, REGLAGES)
    assert [e.id for e in els] == ["s1", "s7"]
    e = els[0]
    assert e.genre == "promo" and e.bucket == BUCKET_PUBLICITE == "publicite" and e.chemin == "sons/s1.mp3" == chemin_promo("s1")
    assert e.empreinte == a_jour and e.version_id == "v1" and e.langue == "fr"
    # Forcé : refait même à jour.
    assert [x.id for x in elements_promo(videos(), [scenes[5]], REGLES, REGLAGES, frozenset({"s6"}))] == ["s6"]


def test_empreinte_comme_les_autres_sons():
    assert empreinte_promo(TEXTE, REGLES, REGLAGES) == preparer(TEXTE, "fr", REGLES, REGLAGES)[1]
    assert empreinte_promo("", REGLES, REGLAGES) is None
    # Une autre voix change l'empreinte (comme pour les leçons) ; celle de M. Beta (m-beta.wav) garde les réglages.
    assert reglages_du_professeur(REGLAGES, FICHIER_REFERENCE) is REGLAGES
    assert empreinte_promo(TEXTE, REGLES, reglages_du_professeur(REGLAGES, "autre.wav")) != empreinte_promo(TEXTE, REGLES, REGLAGES)


def test_priorite_avant_tout():
    promo = elements_promo(videos(), [scene("s9", sort_order=2), scene("s1", sort_order=1)], REGLES, REGLAGES)
    lecon = Element(genre="phrase", id="p1", lesson_id="L1", version_id="V1", statut="publie", texte="x", texte_normalise="x",
                    empreinte="e", ancien_audio_key=None, ordre=(0, 0))
    mbeta = Element(genre="mbeta", id="m1", lesson_id="phrases", version_id="", statut="publie", texte="x", texte_normalise="x",
                    empreinte="e", ancien_audio_key=None, ordre=(0, 0))
    assert [e.id for e in trier([lecon, mbeta, *promo])] == ["s1", "s9", "m1", "p1"]


class FauxSb:
    def __init__(self, scenes, panne=False):
        self.tables = {"promo_videos": videos(), "promo_scenes": scenes}
        self.panne, self.envois, self.effaces, self.copies = panne, [], [], []

    def lire(self, table, select, filtres=None):
        if self.panne:
            raise RuntimeError("table absente")
        rows = self.tables[table]
        f = filtres or {}
        if f.get("status", "").startswith("eq."):
            rows = [r for r in rows if r["status"] == f["status"][3:]]
        return [dict(r) for r in rows]

    def lire_parmi(self, table, select, colonne, valeurs):
        return [dict(r) for r in self.tables[table] if r[colonne] in valeurs]

    def modifier(self, table, ident, valeurs):
        for r in self.tables[table]:
            if r["id"] == ident:
                r.update(valeurs)
                return [dict(r)]
        return []

    def televerser(self, bucket, chemin, contenu, type_mime="audio/mpeg"):
        self.envois.append((bucket, chemin))

    def effacer(self, bucket, chemins):
        self.effaces.append((bucket, list(chemins)))

    def copier(self, *a):
        self.copies.append(a)

    def utilise(self, table, cle):
        raise AssertionError("jamais pour une scène publicitaire")


def test_lecture_dans_la_base_avec_la_voix_de_m_beta():
    sb = FauxSb([scene("s1"), scene("s2", voice="enregistrement")])
    els = generer.elements_publicite(sb, REGLES, REGLAGES, FICHIER_REFERENCE)
    assert [(e.id, e.voix, e.nom_professeur) for e in els] == [("s1", FICHIER_REFERENCE, "M. Beta")]
    assert generer.elements_publicite(FauxSb([], panne=True), REGLES, REGLAGES, FICHIER_REFERENCE) == []  # base pas à jour


@dataclass
class Res:
    son: list
    repris: bool = False
    douteux: bool = False
    raisons: tuple = ()
    entendu: str = ""


class FauxSynth:
    sr = 24000
    ecouteur = None

    def __init__(self, douteux=False):
        self.douteux, self.lus = douteux, []

    def generer_morceaux(self, morceaux):
        # La fabrication passe par generer_morceaux : écoute, bruit et traîne y sont faits, comme pour les leçons.
        self.lus.append(morceaux)
        return Res([0.0] * 2400, douteux=self.douteux, raisons=("bruit",) if self.douteux else ())


def test_fabrication_dans_publicite_et_hash(monkeypatch, tmp_path):
    monkeypatch.setattr(synthese, "en_mp3", lambda son, sr, sortie, kbps, freq: b"mp3")
    sb = FauxSb([scene("s1", audio_key="sons/ancien-s1.mp3", audio_text_hash="vieux")])
    el = generer.elements_publicite(sb, REGLES, REGLAGES, FICHIER_REFERENCE)[0]
    bilan = Bilan()
    assert generer.traiter(sb, FauxSynth(), el, REGLES, REGLAGES, tmp_path, bilan) is True
    assert sb.envois == [("publicite", "sons/s1.mp3")]
    ligne = sb.tables["promo_scenes"][0]
    assert ligne["audio_key"] == "sons/s1.mp3" and ligne["audio_text_hash"] == empreinte_promo(TEXTE, REGLES, REGLAGES)
    assert sb.effaces == [("publicite", ["sons/ancien-s1.mp3"])]  # l'autre ancien fichier de la scène
    assert all(b != BUCKET_SONS for b, _ in sb.envois)


def test_texte_change_pendant_la_fabrication(monkeypatch, tmp_path):
    monkeypatch.setattr(synthese, "en_mp3", lambda *a: b"mp3")
    sb = FauxSb([scene("s1")])
    el = generer.elements_publicite(sb, REGLES, REGLAGES, FICHIER_REFERENCE)[0]
    sb.tables["promo_scenes"][0]["spoken_text"] = "Un autre texte."
    generer.traiter(sb, FauxSynth(), el, REGLES, REGLAGES, tmp_path, Bilan())
    assert sb.tables["promo_scenes"][0]["audio_text_hash"] is None  # refait au prochain passage


def test_douteux_compte_comme_les_lecons(monkeypatch, tmp_path):
    monkeypatch.setattr(synthese, "en_mp3", lambda *a: b"mp3")
    sb = FauxSb([scene("s1")])
    el = generer.elements_publicite(sb, REGLES, REGLAGES, FICHIER_REFERENCE)[0]
    bilan = Bilan()
    assert generer.traiter(sb, FauxSynth(douteux=True), el, REGLES, REGLAGES, tmp_path, bilan) is False
    assert len(bilan.douteux) == 1 and bilan.douteux[0].startswith("promo `s1`")


def test_jamais_reutilise_depuis_les_lecons(monkeypatch):
    el = elements_promo(videos(), [scene("s1")], REGLES, REGLAGES)[0]

    class Sb:
        def lire(self, *a, **k):
            return []
    monkeypatch.setattr(generer, "lire_index", lambda sb: {el.empreinte: ["L1/v1/phrase-a1.mp3"]})
    assert generer.passe_reutilisation(Sb(), [el], REGLES, Bilan(), frozenset()) == [el]


def test_pas_de_controle_des_scenes():
    el = elements_promo(videos(), [scene("s1", audio_key="sons/s1.mp3", audio_text_hash="x")], REGLES, REGLAGES)[0]
    assert el.ancien_audio_key and generer.sons_a_controler([el]) == []


def test_aucun_texte_dans_le_journal_public(monkeypatch):
    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    el = elements_promo(videos(), [scene("s1")], REGLES, REGLAGES)[0]
    ligne = generer.ligne_douteuse(el, ("bruit",))
    assert "ProfDomi" not in ligne and "révisez" not in ligne
    assert Path(el.chemin).name == "s1.mp3"
