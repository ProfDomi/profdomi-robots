"""Un professeur virtuel par matière (mise à jour n° 15) : sa voix, ses phrases, les leçons de sa matière."""
import generer
from mbeta.rapport import Bilan
from mbeta.selection import (
    FICHIER_REFERENCE,
    Professeur,
    chemin_phrase,
    matieres_des_lecons,
    message_sans_voix,
    par_voix,
    professeur_de_la_matiere,
    professeurs,
    reglages_du_professeur,
    message_voix_de_secours,
    voix_de_secours,
)
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser
from test_passe_reutilisation import FauxSupabase

REGLES = charger_regles()
REGLAGES = charger_reglages()


def h(t, reglages=REGLAGES):
    return empreinte(normaliser(t, REGLES), reglages)


def base_avec_professeurs(zeta_voix=None):
    """Deux leçons de philosophie (L1, L2) et une de français (L3)."""
    sb = FauxSupabase()
    t = sb.tables
    t["ai_professors"] = [
        {"id": "pB", "name": "M. Beta", "subject_id": "philo", "voice_reference_key": "m-beta.wav", "active": True},
        {"id": "pZ", "name": "Mme Zêta", "subject_id": "fr", "voice_reference_key": zeta_voix, "active": True},
        {"id": "pY", "name": "Miss Ygreta", "subject_id": "en", "voice_reference_key": "ygreta.wav", "active": False},
    ]
    t["lessons"][0]["theme_id"] = "th-philo"
    t["lessons"][1]["theme_id"] = "th-philo"
    t["lessons"].append({"id": "L3", "number": 1, "theme_id": "th-fr"})
    t["themes"] = [{"id": "th-philo", "competency_id": "c-philo"}, {"id": "th-fr", "competency_id": "c-fr"}]
    t["competencies"] = [{"id": "c-philo", "subject_id": "philo"}, {"id": "c-fr", "subject_id": "fr"}]
    t["lesson_versions"].append({"id": "f1", "lesson_id": "L3", "status": "publie", "title": "Le résumé", "objectives": None,
                                 "learning_situation": None, "situation_instruction": None})
    t["lesson_sections"].append({"id": "fs", "version_id": "f1", "sort_order": 1, "parent_id": None, "level": 1, "code": "I", "title": "Lire",
                                 "audio_key": None, "audio_text_hash": None})
    t["lesson_sentences"].append({"id": "fa", "section_id": "fs", "sort_order": 1, "text": "Lire le sujet.", "audio_key": None, "audio_text_hash": None})
    t["mbeta_phrases"] = [
        {"id": "m1", "professor_id": "pB", "moment": "accueil", "text": "Bonjour.", "sort_order": 1, "audio_key": None, "audio_text_hash": None},
        {"id": "z1", "professor_id": "pZ", "moment": "accueil", "text": "Bonjour.", "sort_order": 1, "audio_key": None, "audio_text_hash": None},
    ]
    sb.fichiers.add("m-beta.wav")  # voix de référence de M. Beta (stockage voix-reference)
    if zeta_voix:
        sb.fichiers.add(zeta_voix)
    return sb


def test_professeurs_et_matiere_des_lecons():
    profs = professeurs([{"id": "p", "name": "Mme Zêta", "subject_id": "fr", "voice_reference_key": " ", "active": None}])
    assert profs == [Professeur(id="p", nom="Mme Zêta", matiere="fr", voix=None, actif=True)]
    matiere = matieres_des_lecons([{"id": "L1", "theme_id": "t"}, {"id": "L2", "theme_id": None}], [{"id": "t", "competency_id": "c"}], [{"id": "c", "subject_id": "fr"}])
    assert matiere == {"L1": "fr", "L2": None}
    inactif = Professeur(id="y", nom="Miss Ygreta", matiere="en", voix="y.wav", actif=False)
    assert professeur_de_la_matiere([*profs, inactif], "fr").nom == "Mme Zêta"
    assert professeur_de_la_matiere([inactif], "en") is None


def test_la_voix_entre_dans_lempreinte_sauf_pour_m_beta():
    # M. Beta garde ses empreintes : aucun son déjà fait n'est refait.
    assert reglages_du_professeur(REGLAGES, FICHIER_REFERENCE) is REGLAGES
    zeta = reglages_du_professeur(REGLAGES, "pZ.wav")
    assert h("Bonjour.", zeta) != h("Bonjour.")
    assert chemin_phrase("z1", "abcdef1234567890", "pZ") == "phrases/pZ/z1-abcdef123456.mp3"
    assert chemin_phrase("m3", "abcdef1234567890") == "phrases/m3-abcdef123456.mp3"  # ancien chemin, toujours valable


def test_choix_de_la_voix_par_matiere():
    sb = base_avec_professeurs(zeta_voix="pZ.wav")
    absents = []
    elements = generer.collecter(sb, REGLES, REGLAGES, frozenset(), absents)
    par_id = {e.id: e for e in elements}
    # philosophie → M. Beta (sa voix, empreintes inchangées) ; français → Mme Zêta (sa voix)
    assert par_id["a2"].voix == "m-beta.wav" and par_id["a2"].nom_professeur == "M. Beta" and par_id["a2"].empreinte == h("Lire le sujet.")
    assert par_id["fa"].voix == "pZ.wav" and par_id["fa"].nom_professeur == "Mme Zêta"
    assert par_id["fa"].empreinte == h("Lire le sujet.", reglages_du_professeur(REGLAGES, "pZ.wav"))
    # phrases de chaque professeur, rangées sous phrases/<id professeur>/
    assert par_id["m1"].chemin.startswith("phrases/pB/m1-") and par_id["z1"].chemin.startswith("phrases/pZ/z1-")
    assert [v for v, _ in par_voix(elements)] == ["m-beta.wav", "pZ.wav"]
    assert absents == []
    # Même texte, voix différente : le son de M. Beta n'est jamais repris pour Mme Zêta.
    restants = generer.passe_reutilisation(sb, elements, REGLES, Bilan(), frozenset())
    assert "fa" in [e.id for e in restants]
    assert "a2" not in [e.id for e in restants]


def test_professeur_sans_voix_prend_la_voix_de_m_beta():
    """Ordre n° 36 : en attendant sa voix, Mme Zêta lit ses phrases et ses leçons avec la voix de M. Beta."""
    sb = base_avec_professeurs(zeta_voix=None)
    absents = []
    elements = generer.collecter(sb, REGLES, REGLAGES, frozenset(), absents)
    par_id = {e.id: e for e in elements}
    # Ses 20 phrases et les leçons de sa matière : à son nom, rangées sous phrases/pZ/, avec la voix de M. Beta.
    assert par_id["z1"].nom_professeur == "Mme Zêta" and par_id["z1"].voix == FICHIER_REFERENCE and par_id["z1"].chemin.startswith("phrases/pZ/z1-")
    assert par_id["fa"].nom_professeur == "Mme Zêta" and par_id["fa"].voix == FICHIER_REFERENCE
    assert par_id["fa"].empreinte == h("Lire le sujet.")  # même voix que M. Beta : mêmes réglages
    assert sum(1 for e in elements if e.nom_professeur == "Mme Zêta") == 4  # phrase, fiche, titre de partie, phrase de leçon
    # Compte rendu : « professeurs sans voix propre : voix de M. Beta utilisée ».
    assert absents == ["professeurs sans voix propre : voix de M. Beta utilisée (Mme Zêta)"]
    texte = Bilan(sans_voix=absents).texte()
    assert "🔈 professeurs sans voix propre : voix de M. Beta utilisée (Mme Zêta)" in texte and "Professeurs sautés" not in texte
    # Miss Ygreta est inactive : rien n'est lu pour elle, rien n'est signalé.
    assert not any("Ygreta" in a for a in absents) and not any(e.nom_professeur == "Miss Ygreta" for e in elements)
    # Le message d'un professeur sauté reste disponible (autres cas).
    assert message_sans_voix(Professeur("p", "Mme Zêta", "fr", None, True), 0) == "Mme Zêta : pas encore de voix"


def test_voix_de_secours_celle_de_m_beta():
    beta = Professeur("pB", "M. Beta", "philo", "pB-2026.wav", True)
    zeta = Professeur("pZ", "Mme Zêta", "fr", None, True)
    assert voix_de_secours([zeta, beta]) == "pB-2026.wav"  # sa voix de référence enregistrée
    assert voix_de_secours([zeta]) == FICHIER_REFERENCE  # sinon m-beta.wav
    assert message_voix_de_secours(["Mme Zêta", "M. Alpha"]) == "professeurs sans voix propre : voix de M. Beta utilisée (Mme Zêta, M. Alpha)"


def test_voix_de_reference_absente_du_stockage():
    sb = base_avec_professeurs(zeta_voix="pZ.wav")
    sb.fichiers.discard("pZ.wav")
    elements = generer.collecter(sb, REGLES, REGLAGES)
    assert generer.voix_absentes(sb, elements) == {"pZ.wav": "Mme Zêta"}
    assert "Mme Zêta" in generer.msg_reference("Mme Zêta", "pZ.wav")


def test_sans_table_des_professeurs_ancien_fonctionnement():
    """Base pas encore à jour : M. Beta lit tout, avec m-beta.wav, chemins inchangés."""
    sb = FauxSupabase()
    elements = generer.collecter(sb, REGLES, REGLAGES)
    assert elements and all(e.voix == FICHIER_REFERENCE and e.professeur is None for e in elements)
