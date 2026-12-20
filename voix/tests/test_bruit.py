"""Ordre n° 90 — bruits (ronflements, souffles) et traîne après le dernier mot.

Les sons sont synthétiques : une « parole » (harmoniques d'une voix, syllabes de 0,25 s, vers −18 dBFS), un souffle
(bruit filtré, vers −35 dBFS), un ronflement (grondement grave modulé, vers −28 dBFS), un silence de pièce (−70 dBFS).
"""
import json

import pytest

np = pytest.importorskip("numpy")

from generer import Douteux, controler, ligne_controle  # noqa: E402
from mbeta.bruit import (  # noqa: E402
    DEFAUTS_BRUIT, RAISON_BRUIT, couper_traine, dernier_mot_retrouve, energies_db, fin_de_parole, fin_de_parole_sure, passages_bruyants,
    reglages_bruit, seuil_bruit,
)
from mbeta.budget import ecrire_progres, lire_a_refaire, lire_progres  # noqa: E402
from mbeta.ecoute import RAISON, reglages_ecoute  # noqa: E402
from mbeta.selection import Element  # noqa: E402
from mbeta.texte import HORS_EMPREINTE, charger_reglages, empreinte  # noqa: E402

SR = 16000
RB = reglages_bruit(charger_reglages())
_rng = np.random.default_rng(90)


def _db(x) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-12))


def _niveau(x, dbfs):
    return (x * (10 ** (dbfs / 20) / (np.sqrt(np.mean(np.square(x))) + 1e-12))).astype(np.float32)


def silence(s, dbfs=-70.0):
    return _niveau(_rng.standard_normal(int(s * SR)), dbfs)


def parole(s, debut=0.0, fin="mot"):
    """Des syllabes (0,25 s) de voix : harmoniques de 140 Hz, enveloppe en cloche. Renvoie (son, mots entendus) :
    (début, fin, mot) ; le dernier mot entendu est `fin`."""
    t = np.arange(int(s * SR)) / SR
    voix = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 8))
    env = np.clip(np.sin(np.pi * (t % 0.25) / 0.25), 0, 1) ** 0.6
    son = _niveau(voix * env, -18) + silence(s)
    # Un « mot » toutes les deux syllabes ; l'écoute donne des bornes un peu larges.
    bornes = [(debut + a, debut + min(s, a + 0.5), "mot") for a in np.arange(0, s, 0.5)]
    bornes[-1] = (*bornes[-1][:2], fin)
    return son, bornes


def souffle(s, dbfs=-35.0):
    b = _rng.standard_normal(int(s * SR))
    b = np.convolve(b, np.ones(8) / 8, mode="same")  # bruit adouci (souffle)
    return _niveau(b, dbfs)


def ronflement(s, dbfs=-28.0):
    t = np.arange(int(s * SR)) / SR
    g = np.sin(2 * np.pi * 70 * t) * (1 + 0.6 * np.sin(2 * np.pi * 3 * t)) + 0.3 * _rng.standard_normal(len(t))
    return _niveau(g, dbfs)


def assembler(*bouts):
    """(son, bornes) mis bout à bout ; un bout sans bornes est un passage sans mot."""
    sons, bornes, t = [], [], 0.0
    for b in bouts:
        son, mots = b if isinstance(b, tuple) else (b, [])
        sons.append(son)
        bornes += [(t + m[0], t + m[1], *m[2:]) for m in mots]
        t += len(son) / SR
    return np.concatenate(sons).astype(np.float32), bornes


# ---------------------------------------------------------------- Réglages

def test_reglages_dans_le_fichier_hors_empreinte():
    brut = json.loads((__import__("pathlib").Path(__file__).resolve().parents[1] / "reglages.json").read_text(encoding="utf-8"))
    assert {k for k in DEFAUTS_BRUIT} <= set(brut["ecoute"])  # section « ecoute »
    assert {"traine_apres_ms", "traine_fondu_ms"} <= set(brut["reprise"])  # section « reprise »
    assert {"ecoute", "reprise"} <= HORS_EMPREINTE
    r = charger_reglages()
    autre = {**r, "ecoute": {**r["ecoute"], "bruit_seuil_dbfs": -30, "bruit_duree_min_s": 2}, "reprise": {**r["reprise"], "traine_apres_ms": 500}}
    assert empreinte("Une phrase.", r) == empreinte("Une phrase.", autre)  # les sons faits ne sont pas refaits
    assert RB["traine_apres_ms"] == 200 and RB["bruit_duree_min_s"] == 0.6


def test_seuil_au_dessus_du_silence():
    son, _ = assembler(silence(2), parole(1))
    db = energies_db(son, SR, 20)
    assert seuil_bruit(db, RB) == pytest.approx(RB["bruit_seuil_dbfs"])  # silence à −70 : le seuil fixe l'emporte
    # Fond de pièce à −50 dB : le silence compté ne dépasse pas −55, seuil à −40 (le fond lui-même n'est pas du bruit).
    assert seuil_bruit(energies_db(silence(2, -50), SR, 20), RB) == pytest.approx(-40)
    # Son sans vrai silence (que de la parole et du bruit) : même seuil, la parole ne sert pas de « silence ».
    son, _ = assembler(parole(2), souffle(1))
    assert seuil_bruit(energies_db(son, SR, 20), RB) == pytest.approx(-40)


# ---------------------------------------------------------------- Détection

def test_parole_puis_une_seconde_de_bruit_douteuse():
    son, bornes = assembler(parole(2.0), souffle(1.0))
    p = passages_bruyants(son, SR, bornes, RB)
    assert len(p) == 1 and 0.75 < p[0].duree <= 1.0 and p[0].debut == pytest.approx(2.12, abs=0.05)
    assert -38 < p[0].niveau_db < -32
    son2, bornes2 = assembler(parole(2.0), ronflement(1.0), parole(1.0))
    assert len(passages_bruyants(son2, SR, bornes2, RB)) == 1


def test_parole_avec_une_pause_silencieuse_pas_douteuse():
    son, bornes = assembler(parole(1.5), silence(1.2), parole(1.5), silence(0.4))
    assert passages_bruyants(son, SR, bornes, RB) == []


def test_bruit_court_ou_tres_faible_pas_douteux():
    court, b1 = assembler(parole(1.5), souffle(0.4), parole(1.0))  # une respiration normale (0,4 s)
    faible, b2 = assembler(parole(1.5), souffle(1.0, -62), parole(1.0))  # bien en dessous du seuil
    assert passages_bruyants(court, SR, b1, RB) == [] and passages_bruyants(faible, SR, b2, RB) == []


def test_sans_mot_reconnu_on_ne_juge_pas():
    son, _ = assembler(parole(1.0), souffle(1.0))
    assert passages_bruyants(son, SR, [], RB) == []
    assert passages_bruyants(son, SR, [(0.0, 1.0)], {**RB, "bruit_actif": False}) == []


def test_texte_du_passage_sans_texte_de_lecon():
    son, bornes = assembler(parole(2.0), souffle(1.0))
    t = passages_bruyants(son, SR, bornes, RB)[0].texte()
    assert t.startswith("bruit de 0,") and " s à 2," in t and "dB" in t


# ---------------------------------------------------------------- Traîne

def test_traine_coupee_200_ms_apres_le_dernier_mot_avec_fondu():
    son, bornes = assembler(parole(2.0), ronflement(1.5))
    fin = fin_de_parole(bornes)
    assert fin == pytest.approx(2.0)
    coupe = couper_traine(son, SR, fin, RB)
    assert len(coupe) == int(round(2.2 * SR))
    assert coupe[-1] == 0.0 and abs(coupe[-int(0.04 * SR)]) <= abs(son[len(coupe) - int(0.04 * SR)]) + 1e-6  # fondu
    assert passages_bruyants(coupe, SR, bornes, RB) == []  # le ronflement de la fin est parti
    # Rien à couper : le son finit déjà avant ; aucun mot reconnu : inchangé.
    assert len(couper_traine(son[: int(2.1 * SR)], SR, fin, RB)) == int(2.1 * SR)
    assert len(couper_traine(son, SR, None, RB)) == len(son)


# ---------------------------------------------------------------- Dans la synthèse (reprise comme les autres douteux)

class EcouteMots:
    """L'écoute simulée avec les bornes des mots : renvoie, essai après essai, (texte, bornes)."""

    def __init__(self, reponses):
        self.reponses, self.temps_s, self.nombre = list(reponses), 0.0, 0

    def transcrire_mots(self, son, sr, langue="fr"):
        self.nombre += 1
        return self.reponses[min(self.nombre - 1, len(self.reponses) - 1)]


TEXTE = "Lisez le sujet plusieurs fois avant de commencer."


def _synth(sons, reponses):
    from mbeta.synthese import Synthetiseur

    s = object.__new__(Synthetiseur)
    s.reglages = charger_reglages()
    s.sr = SR
    s.ecouteur = EcouteMots(reponses)
    s.reglages_e = reglages_ecoute(s.reglages)
    appels = []

    def faux(texte, graine):
        appels.append(graine)
        return sons[min(len(appels) - 1, len(sons) - 1)], []

    s._synth = faux
    return s, appels


def test_synthese_bruit_apres_le_dernier_mot_entendu_repris_avec_une_nouvelle_graine():
    # Ordre n° 94 : un bruit qu'on ne peut pas couper (ici après le dernier mot entendu, qui n'est pas le dernier mot
    # du texte) fait refaire le son, avec une nouvelle graine. (Un bruit entre deux mots est coupé : test_reparation.py.)
    bruite, b1 = assembler(parole(3.0, fin="écrire"), ronflement(1.0))
    propre, b2 = assembler(parole(3.5, fin="commencer"))
    s, appels = _synth([bruite, propre], [(TEXTE, b1), (TEXTE, b2)])
    son, repris, douteux = s._morceau(TEXTE, 2026)
    assert appels == [2026, 2027] and repris and not douteux
    assert s.derniere_evaluation.bruits == ()


def test_synthese_toujours_bruite_reste_douteux_raison_bruit():
    # Ordre n° 94 : bruit impossible à couper à chaque essai : 3 essais au plus, puis « à écouter ».
    bruite, b1 = assembler(parole(3.0, fin="écrire"), souffle(1.0))
    s, appels = _synth([bruite], [(TEXTE, b1)])
    res = s.generer(TEXTE)
    assert res.douteux and RAISON_BRUIT in res.raisons and RAISON not in res.raisons
    assert len(appels) == 3 and res.essais == 3  # 3 essais au plus (le texte n'a pas de virgule)
    assert any(r.startswith("à écouter : 3 essais") for r in res.raisons)


def test_synthese_dernier_mot_reconnu_puis_ronflement_coupe_et_plus_douteux():
    son, bornes = assembler(parole(2.0, fin="commencer."), ronflement(1.5))
    s, _ = _synth([son], [(TEXTE, bornes)])
    sortie, repris, douteux = s._morceau(TEXTE, 1)
    silence_fin = int(SR * int(s.reglages["reprise"]["silence_fin_ms"]) / 1000)
    assert not douteux and not repris  # la traîne est coupée : pas de bruit dans ce qui reste
    assert len(sortie) == int(round(2.2 * SR)) + silence_fin
    assert not sortie[-silence_fin:].any()


def test_synthese_pause_silencieuse_pas_douteuse():
    son, bornes = assembler(parole(1.5), silence(1.2), parole(1.5, fin="commencer"))
    s, appels = _synth([son], [(TEXTE, bornes)])
    _, repris, douteux = s._morceau(TEXTE, 1)
    assert appels == [1] and not repris and not douteux


# ---------------------------------------------------------------- Mode contrôle (sons existants)

class EcouteFichiers:
    def __init__(self, sons):
        self.sons, self.temps_s, self.nombre = sons, 0.0, 0

    def ecouter_fichier(self, chemin, langue="fr"):
        self.nombre += 1
        texte, son, bornes = self.sons[chemin]
        return texte, bornes, son, SR


def test_controle_applique_aussi_la_detection_du_bruit(monkeypatch):
    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    el = lambda i, txt: Element("phrase", i, "l2", "v2", "publie", txt, txt, "e" + i, f"a/{i}.mp3", (1, 1))  # noqa: E731
    t1, t2 = "Le commentaire de texte explique un passage.", "Lisez le sujet plusieurs fois."
    bruite, b1 = assembler(parole(2.0, fin="passage"), souffle(1.0))
    propre, b2 = assembler(parole(1.5), silence(1.0), parole(1.0, fin="fois"))
    ecoute = EcouteFichiers({"a/p1.mp3": (t1, bruite, b1), "a/p2.mp3": (t2, propre, b2)})
    douteux = controler(None, [el("p1", t1), el("p2", t2)], ecoute, charger_reglages(), lambda cle: cle)
    assert [(d[0].id, d.raisons) for d in douteux] == [("p1", (RAISON_BRUIT,))]
    assert isinstance(douteux[0], Douteux) and len(douteux[0]) == 3  # (élément, taux, entendu), comme avant
    ligne = ligne_controle(douteux[0])
    assert "bruit en fin de son de 0," in ligne and "commentaire" not in ligne and "`p1`" in ligne  # aucun texte de leçon (public)
    assert douteux[0].bruits[0].en_fin


def test_controle_meme_regle_dernier_mot_non_retrouve_jamais_en_fin_de_son(monkeypatch):
    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    t1 = "Le commentaire de texte explique un passage."
    # L'écoute a entendu « page » au lieu de « passage » : rien n'est dit « en fin de son », le son est jugé tel quel.
    bruite, b1 = assembler(parole(2.0, fin="page"), souffle(1.0))
    el = Element("phrase", "p1", "l2", "v2", "publie", t1, t1, "ep1", "a/p1.mp3", (1, 1))
    douteux = controler(None, [el], EcouteFichiers({"a/p1.mp3": (t1, bruite, b1)}), charger_reglages(), lambda cle: cle)
    assert [d.raisons for d in douteux] == [(RAISON_BRUIT,)] and not douteux[0].bruits[0].en_fin
    assert "bruit de 0," in ligne_controle(douteux[0])


def test_reparation_garde_les_douteux_pas_encore_refaits(tmp_path):
    f = tmp_path / "progres.json"
    ecrire_progres({"a/p1.mp3"}, f, a_refaire={"p1", "p2"})
    assert lire_progres(f) == {"a/p1.mp3"} and lire_a_refaire(f) == {"p1", "p2"}
    ecrire_progres({"a/p1.mp3", "a/p2.mp3"}, f)  # la progression avance : les douteux à refaire restent
    assert lire_a_refaire(f) == {"p1", "p2"}
    ecrire_progres(set(), f, a_refaire={"p2"})
    assert lire_progres(f) == set() and lire_a_refaire(f) == {"p2"}
    ecrire_progres(set(), f, a_refaire=set())
    contenu = json.loads(f.read_text(encoding="utf-8"))
    # Ordre n° 94 : la progression est horodatée (« maj ») pour savoir quelle copie est la plus récente.
    assert lire_a_refaire(f) == set() and {k: v for k, v in contenu.items() if k != "maj"} == {"faits": []} and contenu["maj"] > 0


# ---------------------------------------------------------------- Retouche : on ne coupe que si le dernier mot est retrouvé

def test_dernier_mot_du_texte_non_reconnu_aucune_coupe():
    # Le texte finit par « commencer » ; l'écoute a fini sur « écrire » : la fin n'est pas sûre.
    son, bornes = assembler(parole(2.0, fin="écrire"), ronflement(1.5))
    assert not dernier_mot_retrouve(TEXTE, bornes) and fin_de_parole_sure(TEXTE, bornes) is None
    assert len(couper_traine(son, SR, fin_de_parole_sure(TEXTE, bornes), RB)) == len(son)
    s, _ = _synth([son], [(TEXTE, bornes)])
    sortie, _, douteux = s._morceau(TEXTE, 1)
    silence_fin = int(SR * int(s.reglages["reprise"]["silence_fin_ms"]) / 1000)
    assert len(sortie) == len(son) + silence_fin  # rien n'est coupé
    # La détection du bruit juge le son tel quel : le ronflement de la fin le rend douteux (il sera repris).
    assert douteux and RAISON_BRUIT in s.derniere_evaluation.raisons
    # Aucun mot reconnu, ou seulement de la ponctuation : pas sûr non plus.
    assert fin_de_parole_sure(TEXTE, []) is None and fin_de_parole_sure(TEXTE, [(0.0, 1.0, " … ")]) is None


def test_dernier_mot_retrouve_malgre_majuscules_accents_ponctuation():
    assert dernier_mot_retrouve("Il faut d’abord lire le sujet.", [(0.0, 0.4, " Il"), (2.0, 2.4, " SUJET !")])
    assert dernier_mot_retrouve("Une phrase qui finit par élève.", [(1.0, 1.3, "eleve"), (1.3, 1.35, ".")])  # ponctuation sautée
    assert not dernier_mot_retrouve("Il faut d’abord lire le sujet.", [(2.0, 2.4, " sujets")])


def test_texte_qui_finit_par_un_nombre_reconnu_en_chiffres_la_coupe_a_lieu():
    texte = "La Seconde Guerre mondiale se termine en 1945."
    son, bornes = assembler(parole(2.5, fin=" 1945."), ronflement(1.5))
    assert dernier_mot_retrouve(texte, bornes) and fin_de_parole_sure(texte, bornes) == pytest.approx(2.5)
    # Texte déjà normalisé en lettres (texte lu), entendu en chiffres : même règle.
    assert dernier_mot_retrouve("La guerre se termine en mille neuf cent quarante-cinq.", bornes)
    assert not dernier_mot_retrouve(texte, [(2.0, 2.5, " 1944")])
    s, _ = _synth([son], [(texte, bornes)])
    sortie, repris, douteux = s._morceau(texte, 1)
    silence_fin = int(SR * int(s.reglages["reprise"]["silence_fin_ms"]) / 1000)
    assert len(sortie) == int(round(2.7 * SR)) + silence_fin and not douteux and not repris
