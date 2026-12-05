from mbeta.texte import charger_regles, charger_reglages, decouper, empreinte, normaliser

REGLES = charger_regles()


def test_monsieur_et_cetera():
    assert normaliser("M. Beta explique la liberté, la justice, etc.", REGLES) == (
        "Monsieur Beta explique la liberté, la justice, et cetera"
    )


def test_ne_touche_pas_au_m_dans_un_mot():
    assert normaliser("Le PM. Le mot Merci.", REGLES) == "Le PM. Le mot Merci."


def test_ordinaux():
    assert normaliser("1°) Lire. 2°) Analyser. 3° Rédiger.", REGLES) == (
        "Premièrement, Lire. Deuxièmement, Analyser. Troisièmement, Rédiger."
    )


def test_symboles_decoratifs_et_guillemets():
    assert normaliser("✓ <<La liberté>> • « une illusion » ★", REGLES) == "La liberté une illusion"


def test_retours_a_la_ligne_deviennent_des_pauses():
    assert normaliser("Première idée\nDeuxième idée :\nfin", REGLES) == "Première idée. Deuxième idée : fin"


def test_espaces_multiples():
    assert normaliser("  Il   faut\tlire  le  sujet .  ", REGLES) == "Il faut lire le sujet."


def test_liste_de_remplacements_facile_a_completer():
    regles = REGLES + [{"chercher": "Descartes", "remplacer": "Dé-carte", "mot_entier": True}]
    assert normaliser("Descartes doute.", regles) == "Dé-carte doute."


def test_decoupage_court_inchange():
    assert decouper("Une phrase courte.", 250) == ["Une phrase courte."]


def test_decoupage_aux_ponctuations():
    phrase = "Ceci est une phrase de taille moyenne qui sert au test."
    texte = " ".join([phrase] * 10)
    morceaux = decouper(texte, 250)
    assert len(morceaux) > 1
    assert all(len(m) <= 250 for m in morceaux)
    assert all(m.endswith(".") for m in morceaux)
    assert " ".join(morceaux) == texte


def test_decoupage_phrase_tres_longue_sans_point():
    texte = ", ".join(["une proposition assez longue pour le test"] * 20)
    morceaux = decouper(texte, 250)
    assert all(len(m) <= 250 for m in morceaux)
    assert " ".join(morceaux).replace(" ", "") == texte.replace(" ", "")


def test_decoupage_mot_unique_tres_long():
    morceaux = decouper(" ".join(["mot"] * 200), 50)
    assert all(len(m) <= 50 for m in morceaux)


def test_empreinte_stable_et_sensible():
    r = charger_reglages()
    a = empreinte("Bonjour.", r)
    assert a == empreinte("Bonjour.", dict(r))
    assert len(a) == 64
    assert a != empreinte("Bonjour !", r)
    assert a != empreinte("Bonjour.", {**r, "voix": "mbeta-v2"})
    assert a != empreinte("Bonjour.", {**r, "exaggeration": 0.6})
    assert a == empreinte("Bonjour.", {**r, "_note": "commentaire ignoré"})


def test_reglages_par_defaut():
    r = charger_reglages()
    assert r["voix"] == "mbeta-v1" and r["langue"] == "fr"
    assert r["exaggeration"] == 0.5 and r["cfg_weight"] == 0.5
    assert r["mp3_kbps"] == 48 and r["frequence_hz"] == 24000
