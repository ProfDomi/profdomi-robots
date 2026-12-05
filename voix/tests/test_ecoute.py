"""Ordre n° 47 — vérification par l'écoute (faster-whisper), sons signalés et mode « controle »."""
import os

import pytest

from generer import controler, ligne_douteuse, sons_a_controler
from mbeta.ecoute import DEFAUTS, RAISON, apercu, juger, langue_de_matiere, mots, nombre_fr, reglages_ecoute, taux_erreur
from mbeta.qualite import Evaluation, avec_ecoute, choisir_meilleur
from mbeta.rapport import Bilan
from mbeta.selection import Element
from mbeta.signalements import ids_signales, marquer_refaits, refaits_a_marquer
from mbeta.texte import HORS_EMPREINTE, charger_reglages, empreinte

RE = reglages_ecoute({})


# ---------------------------------------------------------------- Taux d'erreur de mots

def test_taux_identique_malgre_majuscules_accents_ponctuation():
    assert taux_erreur("Toute dissertation commence par une introduction.", "toute dissertation commence par une introduction") == 0.0
    assert taux_erreur("L'élève écoute.", "l eleve ecoute") == 0.0


def test_taux_mot_manquant():
    texte = "Lisez le sujet plusieurs fois avant de commencer"  # 8 mots
    assert taux_erreur(texte, "Lisez le sujet plusieurs fois avant commencer") == pytest.approx(1 / 8)


def test_taux_charabia():
    t = taux_erreur("Le commentaire de texte philosophique explique un passage", "le comtaire de te tex phi lo so phi que ex")
    assert t > 0.6
    assert juger("Le commentaire de texte philosophique explique un passage", "le comtaire de te tex phi lo so phi que ex", RE).douteux


def test_nombres_ecrits_comme_le_texte_lu():
    assert nombre_fr(3) == "trois"
    assert nombre_fr(71) == "soixante et onze"
    assert nombre_fr(80) == "quatre vingts"
    assert nombre_fr(1999) == "mille neuf cent quatre vingt dix neuf"
    assert taux_erreur("Nous l'avons vu dans la leçon 3.", "Nous l'avons vu dans la leçon trois.") == 0.0
    assert taux_erreur("En 2026, le BAC commence.", "En deux mille vingt six, le BAC commence.") == 0.0
    assert mots("Leçon n° 12") == ["lecon", "n", "douze"]


def test_seuil_et_mots_min():
    assert RE["ecoute_taux_max"] == 0.35 and RE["ecoute_mots_min"] == 3 and RE["ecoute_modele"] == "small" and RE["ecoute_active"] is True
    # En dessous de 3 mots : pas de jugement sur le taux (la durée seule décide).
    j = juger("Bonjour.", "Bon soir maman", RE)
    assert not j.douteux and j.taux is None
    # 3 mots et plus : jugé.
    assert juger("Lis le sujet.", "Lis le sujet", RE).taux == 0.0
    assert juger("Lis le sujet.", "dix et trois", RE).douteux
    # Le seuil vient des réglages.
    assert not juger("Lis le sujet deux fois.", "Lis le sujet trois fois", {**RE, "ecoute_taux_max": 0.35}).douteux  # 1/5 = 0,2
    assert juger("Lis le sujet deux fois.", "Lis le sujet trois fois", {**RE, "ecoute_taux_max": 0.1}).douteux


def test_reglages_dans_le_fichier_sans_changer_les_empreintes():
    r = charger_reglages()
    assert reglages_ecoute(r) == {**DEFAUTS, **{k: v for k, v in r["ecoute"].items() if not k.startswith("_")}}
    assert "ecoute" in HORS_EMPREINTE
    # les sons déjà faits restent valables (même empreinte qu'avant l'ordre n° 47)
    assert empreinte("Bonjour.", r) == "cab41f78d85aa1204cd5c483e18e4e10888c04f356311b9960247c0152f1f47d"


def test_langue_de_la_matiere():
    assert [langue_de_matiere(n) for n in ("Philosophie", "Anglais", "Espagnol", "Allemand", None)] == ["fr", "en", "es", "de", "fr"]


# ---------------------------------------------------------------- Choix du meilleur essai

def test_meilleur_essai_plus_petit_taux_puis_debit():
    ev = lambda d, t, e: avec_ecoute(Evaluation(False, (), e), t, d, "x", RAISON)  # noqa: E731
    essais = [(ev(True, 0.6, 1.0), "a"), (ev(True, 0.4, 3.0), "b"), (ev(True, 0.4, 2.0), "c")]
    assert choisir_meilleur(essais)[1] == "c"  # plus petit taux, puis meilleur débit
    assert choisir_meilleur(essais + [(ev(False, 0.2, 9.0), "d")])[1] == "d"  # un essai non douteux d'abord
    assert RAISON in ev(True, 0.6, 1.0).raisons


np = pytest.importorskip("numpy")


class FausseEcoute:
    """L'écoute simulée : renvoie, essai après essai, les textes donnés."""

    def __init__(self, entendus):
        self.entendus, self.temps_s, self.nombre = list(entendus), 0.0, 0

    def transcrire(self, son, sr, langue="fr"):
        self.nombre += 1
        self.temps_s += 0.5
        return self.entendus[min(self.nombre - 1, len(self.entendus) - 1)]

    def transcrire_fichier(self, chemin, langue="fr"):
        return self.transcrire(None, 16000, langue)


def _synth(entendus, duree=3.6):
    from mbeta.synthese import Synthetiseur

    s = object.__new__(Synthetiseur)
    s.reglages = charger_reglages()
    s.sr = 1000
    s.ecouteur = FausseEcoute(entendus)
    s.reglages_e = reglages_ecoute(s.reglages)
    appels = []

    def faux(texte, graine):
        appels.append(graine)
        return np.zeros(int(duree * s.sr), dtype=np.float32), []

    s._synth = faux
    return s, appels


TEXTE = "Lisez le sujet plusieurs fois avant de commencer à écrire."


def test_derapage_entre_dans_la_boucle_des_nouveaux_essais():
    s, appels = _synth(["lisez le su jet plu sieur foi a van", TEXTE])
    _, repris, douteux = s._morceau(TEXTE, 2026)
    assert appels == [2026, 2027] and repris and not douteux
    assert s.derniere_evaluation.taux == 0.0


def test_tous_douteux_garde_le_meilleur_avec_ce_qui_a_ete_entendu():
    s, _ = _synth(["blabla", "lisez le sujet plusieurs fois", "rien du tout"])
    res = s.generer(TEXTE)
    assert res.douteux and RAISON in res.raisons
    assert res.entendu == "lisez le sujet plusieurs fois"  # le plus petit taux
    assert res.taux == pytest.approx(taux_erreur(TEXTE, "lisez le sujet plusieurs fois"))


def test_ecoute_eteinte_comme_avant():
    s, appels = _synth(["blabla"])
    s.ecouteur = None
    _, _, douteux = s._morceau(TEXTE, 1)
    assert appels == [1] and not douteux


def test_ligne_du_rapport_60_caracteres_au_plus():
    el = Element("phrase", "p42", "l2", "v2", "publie", "x", "Le commentaire de texte philosophique consiste à expliquer un passage d'un auteur.", "e", "k", (1, 1))
    ligne = ligne_douteuse(el, (RAISON,), "le comtaire de te tex phi lo so phi que ex pli quer un pa sage dau teur et encore")
    assert "phrase `p42` (publie) — l'écoute ne retrouve pas le texte" in ligne
    assert "« Le commentaire de texte philosophique consiste à expliquer…" in ligne
    assert all(len(x) <= 60 for x in (apercu(el.texte_normalise), apercu("x" * 200)))
    assert "entendu : « le comtaire" in ligne


# ---------------------------------------------------------------- Sons signalés (fausse base)

class FausseBase:
    def __init__(self, ouverts=None, panne=False):
        self.ouverts, self.panne, self.appels = ouverts, panne, []

    def appeler(self, fonction, args=None):
        self.appels.append((fonction, args))
        if self.panne:
            raise RuntimeError("fonction absente")
        return self.ouverts if fonction == "audio_reports_open_ids" else None


def test_lecture_des_signalements():
    assert ids_signales(FausseBase(["p1", "x9"])) == frozenset({"p1", "x9"})
    assert ids_signales(FausseBase([{"element_id": "p1"}, {"id": "p2"}])) == frozenset({"p1", "p2"})
    assert ids_signales(FausseBase(panne=True)) == frozenset()  # base pas encore à jour : on continue
    assert ids_signales(FausseBase(None)) == frozenset()


def test_marquage_refait_seulement_les_signales_reussis():
    sb = FausseBase([])
    assert refaits_a_marquer({"p1", "p2", "p3"}, ["p1", "z", "p3", "p1"]) == ["p1", "p3"]
    assert marquer_refaits(sb, ["p1", "p3"]) is True
    assert sb.appels == [("audio_reports_done", {"p_ids": ["p1", "p3"]})]
    assert marquer_refaits(FausseBase(panne=True), ["p1"]) is False  # restent signalés
    assert marquer_refaits(sb, []) is True and len(sb.appels) == 1


def test_rapport_signales_et_ecoute():
    b = Bilan(generes=4, signales_refaits=2, ecoute_modele="small", ecoute_s=6.0, ecoutes=4, ecoute_chargement_s=12.0)
    b.douteux.append("phrase `p42` (publie) — l'écoute ne retrouve pas le texte : « … »")
    t = b.texte()
    assert "Sons signalés refaits : **2**" in t
    assert "faster-whisper « small », processeur, int8) : **1.5 s par son**" in t
    assert "écoute qui ne retrouve pas le texte" in t


# ---------------------------------------------------------------- Mode « controle »

def test_mode_controle_reecoute_sans_rien_refaire():
    el = lambda i, txt, cle: Element("phrase", i, "l2", "v2", "publie", txt, txt, "e" + i, cle, (1, 1))  # noqa: E731
    elements = [el("p1", "Le commentaire de texte explique un passage.", "a/p1.mp3"), el("p2", "Lisez le sujet plusieurs fois.", "a/p2.mp3"), el("p3", "Sans son.", None)]
    assert [e.id for e in sons_a_controler(elements)] == ["p1", "p2"]
    telecharges = []
    ecoute = FausseEcoute(["le com tai re de tex", "Lisez le sujet plusieurs fois."])
    douteux = controler(None, elements, ecoute, charger_reglages(), lambda cle: telecharges.append(cle) or f"/tmp/{cle}")
    assert telecharges == ["a/p1.mp3", "a/p2.mp3"]
    assert [(e.id, round(t, 2), entendu) for e, t, entendu in douteux] == [("p1", round(taux_erreur("Le commentaire de texte explique un passage.", "le com tai re de tex"), 2), "le com tai re de tex")]


# ---------------------------------------------------------------- Un vrai petit test faster-whisper (si le modèle est là)

@pytest.mark.skipif(os.environ.get("VOIX_ECOUTE_REELLE") != "1", reason="modèle Whisper non disponible ici (VOIX_ECOUTE_REELLE=1 pour le lancer)")
def test_vraie_ecoute_faster_whisper():  # pragma: no cover - lancé seulement avec le modèle en cache
    import wave

    from mbeta.ecoute import Ecouteur

    chemin = os.environ["VOIX_ECOUTE_FICHIER"]  # un son de la leçon, et son texte :
    texte = os.environ["VOIX_ECOUTE_TEXTE"]
    e = Ecouteur(os.environ.get("VOIX_ECOUTE_MODELE", "small"))
    entendu = e.transcrire_fichier(chemin, "fr")
    assert taux_erreur(texte, entendu) <= 0.35, entendu
    assert wave is not None
