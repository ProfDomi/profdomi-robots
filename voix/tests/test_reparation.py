"""Ordre n° 94 — réparer les bruits sans tout refaire.

1. Un bruit entre deux mots est remplacé par 250 ms de silence (fondus de 20 ms), puis le son est réécouté :
   pas de nouvelle synthèse. On ne refait que si le bruit n'est pas entre deux mots ou si la réécoute échoue.
2. Au-delà d'environ 25 s de parole prévue, le texte est fabriqué phrase par phrase : un bruit ne fait refaire
   que son morceau.
3. 3 essais au plus par morceau ; ensuite la version la moins bruitée est gardée, notée « à écouter ».
4. Une respiration (moins de 0,8 s, sous −35 dB, entre deux mots) n'est pas un bruit ; seuils dans reglages.json,
   hors de l'empreinte.
5. La progression est gardée après chaque son terminé (et recopiée dans le stockage) : un arrêt brutal ne fait
   rien perdre.
"""
import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

import generer  # noqa: E402
from mbeta import budget  # noqa: E402
from mbeta.bruit import (  # noqa: E402
    DEFAUTS_BRUIT, RAISON_BRUIT, Passage, couper_bruits, entre_deux_mots, passages_bruyants, reglages_bruit, reparables, respiration,
)
from mbeta.budget import activer_miroir, ecrire_progres, lire_a_refaire, lire_progres, restaurer_progres  # noqa: E402
from mbeta.ecoute import reglages_ecoute  # noqa: E402
from mbeta.selection import Element  # noqa: E402
from mbeta.texte import HORS_EMPREINTE, charger_reglages, decouper, decouper_phrases, decouper_texte, empreinte, parole_prevue_s  # noqa: E402
from test_bruit import SR, assembler, parole, ronflement, souffle  # noqa: E402

RB = reglages_bruit(charger_reglages())
TEXTE = "Lisez le sujet plusieurs fois avant de commencer."


class Ecoute:
    """L'écoute simulée : la réponse dépend du son entendu (sa longueur), pas de l'ordre des appels ;
    `autre(son)` répond pour un son inconnu (un son réparé)."""

    def __init__(self, reponses: dict[int, tuple], autre=None):
        self.reponses, self.autre, self.temps_s, self.nombre = reponses, autre, 0.0, 0

    def transcrire_mots(self, son, sr, langue="fr"):
        self.nombre += 1
        if len(son) in self.reponses:
            return self.reponses[len(son)]
        return self.autre(son)


def synthetiseur(sons_par_texte: dict[str, list], ecoute: Ecoute, reglages=None):
    """Un Synthetiseur sans modèle : `_synth(texte, graine)` rend, appel après appel, les sons prévus pour ce texte."""
    from mbeta.synthese import Synthetiseur

    s = object.__new__(Synthetiseur)
    s.reglages = reglages or charger_reglages()
    s.sr = SR
    s.ecouteur = ecoute
    s.reglages_e = reglages_ecoute(s.reglages)
    appels: list[tuple[str, int]] = []

    def faux(texte, graine):
        n = sum(1 for t, _ in appels if t == texte)
        appels.append((texte, graine))
        sons = sons_par_texte[texte]
        return sons[min(n, len(sons) - 1)], []

    s._synth = faux
    return s, appels


def decale(bornes, t):
    return [(a + t, b + t, *m) for a, b, *m in bornes]


# ---------------------------------------------------------------- 1. Bruit entre deux mots : coupé, sans nouvelle synthèse

def _bruit_au_milieu(texte_reecoute=TEXTE):
    """1,5 s de parole, 1 s de ronflement, 1,5 s de parole. La réécoute du son réparé entend les mêmes mots,
    ceux d'après le bruit avancés d'autant que le son a raccourci."""
    p1, m1 = parole(1.5)
    p2, m2 = parole(1.5, fin="commencer")
    bruite, bornes = assembler((p1, m1), ronflement(1.0), (p2, m2))

    def reecoute(son):
        return texte_reecoute, m1 + decale(m2, 2.5 - (len(bruite) - len(son)) / SR)

    return bruite, bornes, reecoute


def test_bruit_entre_deux_mots_coupe_sans_nouvelle_synthese():
    bruite, bornes, reecoute = _bruit_au_milieu()
    (p,) = passages_bruyants(bruite, SR, bornes, RB)  # le ronflement, entre deux mots
    assert entre_deux_mots(p, bornes)
    ecoute = Ecoute({len(bruite): (TEXTE, bornes)}, reecoute)
    s, appels = synthetiseur({TEXTE: [bruite]}, ecoute)
    son, repris, douteux = s._morceau(TEXTE, 2026)
    assert appels == [(TEXTE, 2026)]  # une seule synthèse
    assert not douteux and not repris and s.coupes == 1
    assert ecoute.nombre == 2  # écouté, puis réécouté après la coupe
    silence_fin = int(SR * int(s.reglages["reprise"]["silence_fin_ms"]) / 1000)
    a, b, pause = int(round(p.debut * SR)), int(round(p.fin * SR)), int(0.25 * SR)
    assert len(son) == len(bruite) - (b - a) + pause + silence_fin
    # À la place du ronflement : 250 ms de vrai silence.
    assert not son[a : a + pause].any()
    assert np.array_equal(son[: a - int(0.02 * SR)], bruite[: a - int(0.02 * SR)])  # la parole d'avant est intacte
    # Fondus de 20 ms de part et d'autre (pas de clic) : le son s'éteint avant et renaît après.
    assert abs(son[a - 1]) < 1e-3 and abs(son[a + pause]) < 1e-3
    res = s.generer(TEXTE)
    assert res.coupes == 1 and res.essais == 1 and not res.douteux


def test_couper_bruits_remplace_chaque_passage_par_250_ms_avec_fondus():
    x = np.ones(SR * 4, dtype=np.float32)
    p = [Passage(1.0, 2.0, -28.0), Passage(2.5, 3.0, -30.0)]
    y = couper_bruits(x, SR, p, RB)
    assert len(y) == len(x) - SR - SR // 2 + 2 * int(0.25 * SR)
    assert not y[SR : SR + int(0.25 * SR)].any()
    m = int(0.02 * SR)
    assert y[SR - m] == pytest.approx(1.0) and y[SR - 1] == pytest.approx(0.0)  # fondu de sortie sur 20 ms
    assert y[SR + int(0.25 * SR)] == pytest.approx(0.0) and y[SR + int(0.25 * SR) + m] == pytest.approx(1.0)  # fondu d'entrée


def test_bruit_pas_entre_deux_mots_ou_reecoute_ratee_on_refait():
    # La réécoute ne retrouve plus le texte : on refait le son (nouvelle graine).
    bruite, bornes, reecoute = _bruit_au_milieu("blabla bla")
    propre, b_propre = assembler(parole(3.5, fin="commencer"))
    ecoute = Ecoute({len(bruite): (TEXTE, bornes), len(propre): (TEXTE, b_propre)}, reecoute)
    s, appels = synthetiseur({TEXTE: [bruite, propre]}, ecoute)
    _, repris, douteux = s._morceau(TEXTE, 2026)
    assert [g for _, g in appels] == [2026, 2027] and repris and not douteux and getattr(s, "coupes", 0) == 0
    # Bruit avant le premier mot, après le dernier, ou à cheval sur un mot (« au milieu d'un mot ») : pas coupable.
    mots = [(1.0, 1.5), (3.0, 3.5)]
    assert entre_deux_mots(Passage(1.8, 2.6, -30), mots)
    assert not entre_deux_mots(Passage(0.0, 0.9, -30), mots)
    assert not entre_deux_mots(Passage(3.6, 4.4, -30), mots)
    assert not entre_deux_mots(Passage(1.3, 2.0, -30), mots)
    assert reparables([Passage(1.8, 2.6, -30), Passage(3.6, 4.4, -30)], mots) == []  # un seul pas coupable : on refait


# ---------------------------------------------------------------- 2. Long texte découpé phrase par phrase

LONG = " ".join([
    "Le commentaire de texte demande de lire le passage plusieurs fois avant de commencer.",
    "Repérez d'abord le thème, puis la thèse de l'auteur.",
    "Relevez ensuite les procédés, en citant toujours le texte.",
    "Organisez vos idées en deux ou trois parties, avec une introduction et une conclusion.",
    "Enfin, relisez votre copie pour corriger les fautes d'orthographe.",
    "Gardez dix minutes pour cette relecture.",
    "Vous verrez, la méthode devient vite naturelle.",
])


def test_long_texte_decoupe_phrase_par_phrase():
    r = charger_reglages()
    assert parole_prevue_s(LONG) > 25  # plus de 25 s de parole prévue (16 caractères ≈ 1 s)
    morceaux = decouper_texte(LONG, r)
    assert len(morceaux) == 7 and morceaux[1] == "Repérez d'abord le thème, puis la thèse de l'auteur."
    assert " ".join(morceaux) == LONG
    # Avant (et pour un texte court) : morceaux regroupés jusqu'à 250 caractères.
    assert len(decouper(LONG, 250)) == 2
    assert decouper_texte(TEXTE, r) == [TEXTE]
    # Une phrase trop longue est coupée aux virgules ; un bout trop court est accolé à son voisin.
    phrase = "Lisez le sujet, " + ", ".join(["soulignez les mots importants du sujet posé"] * 7) + "."
    bouts = decouper_phrases(phrase + " Oui. Très bien.", 250)
    assert all(len(b) <= 250 for b in bouts) and len(bouts) >= 2
    assert bouts[-1].endswith("Oui. Très bien.")


def test_un_bruit_ne_fait_refaire_que_son_morceau():
    r = charger_reglages()
    morceaux = decouper_texte(LONG, r)
    sons, reponses = {}, {}
    for i, m in enumerate(morceaux):
        dernier = m.rstrip(".").split()[-1]
        p, b = parole(round(len(m) / 14, 2) + i * 0.01, fin=dernier)  # un débit normal (14 caractères par seconde)
        sons[m] = [p]
        reponses[len(p)] = (m, b)
    # Le 3e morceau a un bruit qu'on ne peut pas couper (après le dernier mot entendu, qui n'est pas le bon) au 1er essai.
    m3 = morceaux[2]
    p, b = parole(round(len(m3) / 14, 2) + 0.005, fin="autre")
    bruite, bb = assembler((p, b), souffle(1.0))
    sons[m3] = [bruite] + sons[m3]
    reponses[len(bruite)] = (m3, bb)
    s, appels = synthetiseur(sons, Ecoute(reponses))
    res = s.generer(LONG)
    assert not res.douteux and res.morceaux == 7
    assert [t for t, _ in appels].count(m3) == 2  # seul ce morceau est refait
    assert all([t for t, _ in appels].count(m) == 1 for m in morceaux if m != m3)
    assert res.essais == 8


# ---------------------------------------------------------------- 3. Trois essais au plus, la version la moins bruitée

def test_trois_essais_au_plus_puis_la_moins_bruitee_a_ecouter(monkeypatch):
    texte = "Lisez le sujet attentivement, puis cherchez le problème posé par la question."
    versions = []
    for bruit_s in (2.0, 1.0, 1.4):  # 3 essais : le 2e est le moins bruité
        p, b = parole(3.0, fin="autre")  # dernier mot non retrouvé : le bruit de la fin ne peut pas être coupé
        versions.append(assembler((p, b), souffle(bruit_s)))
    reponses = {len(v): (texte, b) for v, b in versions}
    # Le 3e essai est fait aux virgules : ses deux bouts, assemblés avec une pause de 120 ms, donnent la 3e version.
    v3, b3 = versions[2]
    moitie = len(v3) // 2
    reponses[len(v3) + int(SR * 0.12)] = (texte, b3)
    parties = [p.strip() for p in texte.split(", ")]
    sons = {texte: [versions[0][0], versions[1][0]], parties[0] + ",": [v3[:moitie]], parties[1]: [v3[moitie:]]}
    s, appels = synthetiseur(sons, Ecoute(reponses))
    son, repris, douteux = s._morceau(texte, 1)
    assert len([a for a in appels if a[0] == texte]) == 2 and len(appels) == 4  # 2 essais entiers + 1 essai en 2 bouts
    assert s.essais_faits == 3 and douteux and repris
    ev = s.derniere_evaluation
    assert RAISON_BRUIT in ev.raisons and "à écouter : 3 essais, la version la moins bruitée est gardée" in ev.raisons
    assert 0.8 < ev.bruit_s < 1.0  # c'est bien la 2e (1 s de bruit), pas la 1re (2 s) ni la 3e (1,4 s)
    # Dans le compte rendu : compté « à écouter ».
    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    b = generer.Bilan(generes=1, a_ecouter=1, bruits_coupes=2, textes_decoupes=1, essais=9)
    t = b.texte()
    assert "Gardés après 3 essais (version la moins bruitée), à écouter : **1**" in t
    assert "Bruits coupés entre deux mots, sans refaire le son : **2**" in t


# ---------------------------------------------------------------- 4. Respiration

def test_respiration_courte_entre_deux_mots_ignoree():
    # Les bornes des mots sont élargies de 120 ms : un souffle de 1 s donne un passage d'environ 0,76 s.
    souffle_court, b1 = assembler(parole(1.5), souffle(1.0, -38), parole(1.5))
    assert passages_bruyants(souffle_court, SR, b1, {**RB, "bruit_respiration_max_s": 0.0})  # avant l'ordre n° 94 : un « bruit »
    assert passages_bruyants(souffle_court, SR, b1, RB) == []  # moins de 0,8 s sous −35 dB entre deux mots : respiration
    fort, b2 = assembler(parole(1.5), souffle(1.0, -28), parole(1.5))
    assert len(passages_bruyants(fort, SR, b2, RB)) == 1  # au-dessus de −35 dB : un bruit
    long_, b3 = assembler(parole(1.5), souffle(1.6, -38), parole(1.5))
    assert len(passages_bruyants(long_, SR, b3, RB)) == 1  # plus de 0,8 s : un bruit
    fin, b4 = assembler(parole(1.5), souffle(1.5, -38))
    assert len(passages_bruyants(fin, SR, b4, RB)) == 1  # pas entre deux mots (en fin de son) : compté
    assert respiration(Passage(1.0, 1.7, -40), [(0.0, 0.9), (1.8, 2.5)], RB)
    assert not respiration(Passage(1.0, 1.9, -40), [(0.0, 0.9), (2.0, 2.5)], RB)


def test_seuils_dans_reglages_json_sans_changer_l_empreinte():
    brut = json.loads((Path(__file__).resolve().parents[1] / "reglages.json").read_text(encoding="utf-8"))
    e = brut["ecoute"]
    assert e["bruit_respiration_max_s"] == 0.8 and e["bruit_respiration_max_dbfs"] == -35
    assert e["bruit_coupe_silence_ms"] == 250 and e["bruit_coupe_fondu_ms"] == 20
    assert brut["reprise"]["essais_max"] == 3 and brut["reprise"]["decoupage_long_s"] == 25
    assert {"bruit_respiration_max_s", "bruit_respiration_max_dbfs", "bruit_coupe_silence_ms", "bruit_coupe_fondu_ms"} <= set(DEFAUTS_BRUIT)
    assert {"ecoute", "reprise"} <= HORS_EMPREINTE
    # Même empreinte qu'avant l'ordre n° 94 : aucun son déjà fait n'est refait.
    assert empreinte("Bonjour.", charger_reglages()) == "cab41f78d85aa1204cd5c483e18e4e10888c04f356311b9960247c0152f1f47d"


# ---------------------------------------------------------------- 5. Progression gardée après un arrêt brutal


class MachinePerdue(BaseException):
    """GitHub perd sa machine : rien ne se termine proprement (pas d'« except Exception », pas de cache gardé)."""


class Ecoute1:
    def __init__(self):
        self.nombre, self.temps_s, self.modele_nom = 0, 0.0, "small"

    def transcrire_fichier(self, chemin, langue):
        self.nombre += 1
        return "Phrase."


def _el(i, voix="v.wav"):
    return Element("phrase", i, "l", "v", "publie", "Phrase.", "Phrase.", "e" + i, f"a/{i}.mp3", (1, 1), voix=voix)


def test_progression_du_controle_gardee_apres_un_arret_brutal(tmp_path):
    fichier = tmp_path / "cache" / "progres.json"
    stockage: dict[str, bytes] = {}
    activer_miroir(lambda donnees: stockage.__setitem__("copie", donnees))
    try:
        elements = [_el(f"p{i}") for i in range(5)]
        faits: set[str] = set()

        def telecharger(cle):
            if cle == "a/p3.mp3":
                raise MachinePerdue
            return cle

        with pytest.raises(MachinePerdue):
            generer.controler(None, elements, Ecoute1(), charger_reglages(), telecharger, faits, None, lambda f: ecrire_progres(f, fichier))
    finally:
        activer_miroir(None)
    # Après chaque son : le fichier local ET la copie du stockage ont les 3 sons réécoutés.
    assert lire_progres(fichier) == {"a/p0.mp3", "a/p1.mp3", "a/p2.mp3"}
    assert set(json.loads(stockage["copie"])["faits"]) == {"a/p0.mp3", "a/p1.mp3", "a/p2.mp3"}
    assert not fichier.with_name("progres.json.tmp").exists()  # écriture atomique
    # Nouvelle machine, cache perdu : la progression est reprise du stockage.
    neuf = tmp_path / "autre-machine" / "progres.json"
    assert restaurer_progres(lambda: stockage["copie"], neuf)
    assert lire_progres(neuf) == {"a/p0.mp3", "a/p1.mp3", "a/p2.mp3"}
    # Une copie locale plus récente l'emporte ; un stockage vide ou illisible ne change rien.
    ecrire_progres({"a/p0.mp3", "a/p1.mp3", "a/p2.mp3", "a/p3.mp3"}, neuf)
    assert not restaurer_progres(lambda: stockage["copie"], neuf) and len(lire_progres(neuf)) == 4
    assert not restaurer_progres(lambda: None, neuf) and not restaurer_progres(lambda: b"{pas du json", neuf)


def test_miroir_refuse_compte_sans_arreter(tmp_path):
    def refus(_):
        raise RuntimeError("400 mime type not supported")

    activer_miroir(refus)
    try:
        ecrire_progres({"a"}, tmp_path / "p.json")
        ecrire_progres({"a", "b"}, tmp_path / "p.json")
        assert budget.miroir_echecs() == 2 and lire_progres(tmp_path / "p.json") == {"a", "b"}
    finally:
        activer_miroir(None)


class FauxSb:
    def telecharger(self, bucket, chemin):
        return b"voix"


class FauxSynth:
    def __init__(self, reglages, reference, ecouteur):
        self.chargement_s, self.sr = 0.0, SR

    def changer_voix(self, reference):
        pass


def test_generation_progression_apres_chaque_son_puis_arret_brutal(monkeypatch, tmp_path):
    """Contrôle et réparation : 3 douteux à refaire ; la machine est perdue pendant le 3e. Les 2 premiers sont déjà
    notés (nombre de sons du passage, signalements refaits, liste des douteux restants), avant toute fin propre."""
    import mbeta.synthese as synthese

    monkeypatch.setenv("ROBOTS_DEPOT", "public")
    passage = tmp_path / "voix-passage.json"
    monkeypatch.setenv("VOIX_PASSAGE", str(passage))
    progres = tmp_path / "progres.json"
    monkeypatch.setenv("VOIX_CONTROLE_PROGRES", str(progres))
    elements = [_el("p1"), _el("p2"), _el("p3")]
    marques: list[list[str]] = []
    monkeypatch.setattr(generer, "connexion", lambda: FauxSb())
    monkeypatch.setattr(generer, "ids_signales", lambda sb: frozenset({"p1", "p2", "p3"}))
    monkeypatch.setattr(generer, "marquer_refaits", lambda sb, ids: marques.append(list(ids)) or True)
    monkeypatch.setattr(generer, "collecter", lambda *a, **k: list(elements))
    monkeypatch.setattr(generer, "passe_reutilisation", lambda sb, els, *a, **k: els)
    monkeypatch.setattr(generer, "voix_absentes", lambda sb, els: {})
    monkeypatch.setattr(generer, "creer_ecouteur", lambda r, b: None)
    monkeypatch.setattr(generer, "publier", lambda t: None)
    monkeypatch.setattr(synthese, "Synthetiseur", FauxSynth)
    monkeypatch.setattr(generer, "DOSSIER", tmp_path)

    def traiter(sb, synth, el, *a):
        if el.id == "p3":
            raise MachinePerdue
        return True

    monkeypatch.setattr(generer, "traiter", traiter)
    a_refaire = {"p1", "p2", "p3"}
    ecrire_progres(set(), a_refaire=a_refaire)
    essayes: set[str] = set()
    with pytest.raises(MachinePerdue):
        generer.generer(5, frozenset(a_refaire), essayes, lambda: ecrire_progres(lire_progres(), a_refaire=a_refaire - essayes))
    # Déjà gardé avant l'arrêt brutal :
    assert lire_a_refaire(progres) == {"p3"}  # seuls les sons pas encore refaits restent à refaire
    assert json.loads(passage.read_text(encoding="utf-8")) == {"sons": 2}  # nombre de sons du passage
    assert [i for lot in marques for i in lot] == ["p1", "p2"]  # signalements refaits marqués au fil de l'eau
