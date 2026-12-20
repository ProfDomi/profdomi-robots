import pytest

from mbeta.qualite import choisir_meilleur, duree_anormale, evaluer, fin_forcee_douteuse
from mbeta.texte import HORS_EMPREINTE, charger_reglages, decouper_virgules, empreinte

REPRISE = charger_reglages()["reprise"]
LONG_TAIL = "forcing EOS token, long_tail=tensor(True), alignment_repetition=tensor(False), token_repetition=False"
REPETITION = "forcing EOS token, long_tail=tensor(False), alignment_repetition=tensor(False), token_repetition=True"


def test_avertissements_du_modele():
    assert fin_forcee_douteuse([REPETITION])
    assert not fin_forcee_douteuse([LONG_TAIL])  # le texte était entièrement lu
    assert fin_forcee_douteuse([LONG_TAIL], compter_long_tail=True)
    assert not fin_forcee_douteuse(["loaded PerthNet"])


def test_duree_anormalement_courte():
    # 70 caractères en 4,2 s ≈ 17 car./s : normal ; en 2 s = 35 car./s : coupé
    assert not duree_anormale(70, 4.2, 25)
    assert duree_anormale(70, 2.0, 25)
    assert duree_anormale(10, 0, 25)
    assert not duree_anormale(0, 0, 25)


def test_evaluation_et_meilleur_essai():
    mauvais = evaluer(70, 2.0, [], REPRISE)
    douteux_mais_proche = evaluer(70, 4.0, [REPETITION], REPRISE)
    bon = evaluer(70, 4.4, [LONG_TAIL], REPRISE)
    assert mauvais.douteux and "durée trop courte" in mauvais.raisons
    assert douteux_mais_proche.douteux and not bon.douteux
    assert choisir_meilleur([(mauvais, "a"), (douteux_mais_proche, "b"), (bon, "c")])[1] == "c"
    assert choisir_meilleur([(mauvais, "a"), (douteux_mais_proche, "b")])[1] == "b"  # durée la plus cohérente


def test_decoupage_aux_virgules():
    texte = "Lisez le sujet attentivement, soulignez les mots importants, puis cherchez le problème posé."
    assert decouper_virgules(texte) == [
        "Lisez le sujet attentivement,",
        "soulignez les mots importants,",
        "puis cherchez le problème posé.",
    ]
    # les bouts trop courts sont recollés
    assert decouper_virgules("Oui, mais pourquoi donc faudrait-il douter de tout ?") == [
        "Oui, mais pourquoi donc faudrait-il douter de tout ?"
    ]
    assert decouper_virgules("Sans virgule du tout.") == ["Sans virgule du tout."]


def test_les_reglages_de_reprise_ne_changent_pas_lempreinte():
    r = charger_reglages()
    assert "reprise" in HORS_EMPREINTE
    sans = {k: v for k, v in r.items() if k != "reprise"}
    assert empreinte("Bonjour.", r) == empreinte("Bonjour.", sans)
    assert empreinte("Bonjour.", r) == empreinte("Bonjour.", {**r, "reprise": {"nouveaux_essais": 9}})
    # même valeur qu'avant l'ordre 5 bis : les 6 sons déjà faits restent valables
    assert empreinte("Bonjour.", r) == "cab41f78d85aa1204cd5c483e18e4e10888c04f356311b9960247c0152f1f47d"


np = pytest.importorskip("numpy")


def _synthetiseur(reponses):
    """Synthétiseur sans modèle : `reponses` = liste de (durée en s, avertissements)."""
    from mbeta.synthese import Synthetiseur

    s = object.__new__(Synthetiseur)
    s.reglages = charger_reglages()
    s.sr = 1000
    appels = []

    def faux_synth(texte, graine):
        duree, messages = reponses[min(len(appels), len(reponses) - 1)]
        appels.append((texte, graine))
        return np.zeros(int(duree * s.sr), dtype=np.float32), messages

    s._synth = faux_synth
    return s, appels


def test_reprise_avec_une_autre_graine_puis_silence_de_fin():
    texte = "Lisez le sujet plusieurs fois avant de commencer à écrire."  # 58 caractères
    s, appels = _synthetiseur([(1.0, [REPETITION]), (3.6, [LONG_TAIL])])
    son, repris, douteux = s._morceau(texte, 2026)
    assert repris and not douteux
    assert [g for _, g in appels] == [2026, 2027]
    assert len(son) == int(3.6 * 1000) + 150  # + 150 ms de silence


def test_decoupe_aux_virgules_si_les_essais_restent_douteux():
    texte = "Lisez le sujet attentivement, soulignez les mots importants, puis cherchez le problème posé."
    s, appels = _synthetiseur([(1.0, [REPETITION])] * 2 + [(2.0, [])])
    son, repris, douteux = s._morceau(texte, 1)
    # Ordre n° 94 (3 essais au plus) : 2 essais entiers, puis le 3e et dernier essai en 3 morceaux aux virgules.
    assert len(appels) == 2 + 3
    assert appels[2][0] == "Lisez le sujet attentivement,"
    assert repris and not douteux  # 3 × 2 s ≈ 15 car./s : cohérent


def test_reste_douteux_si_rien_ne_marche():
    s, _ = _synthetiseur([(0.5, [REPETITION])])
    _, repris, douteux = s._morceau("Une phrase sans virgule mais assez longue pour le test.", 1)
    assert repris and douteux
