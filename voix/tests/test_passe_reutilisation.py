import generer
from mbeta.rapport import Bilan
from mbeta.texte import charger_regles, charger_reglages, empreinte, normaliser

REGLES = charger_regles()
REGLAGES = charger_reglages()


def h(t):
    return empreinte(normaliser(t, REGLES), REGLAGES)


class FauxSupabase:
    """Base et stockage en mémoire."""

    def __init__(self):
        self.tables = {
            # La fiche est rangée dans chaque version (mise à jour n° 6).
            "lesson_versions": [
                {"id": "v1", "lesson_id": "L1", "status": "publie", "title": "Lire le sujet", "objectives": None,
                 "learning_situation": None, "situation_instruction": None},
                {"id": "v2", "lesson_id": "L1", "status": "soumis", "title": "Lire le sujet", "objectives": "Nouveaux objectifs.",
                 "learning_situation": "", "situation_instruction": None},
                {"id": "w1", "lesson_id": "L2", "status": "publie", "title": "Autre", "objectives": None,
                 "learning_situation": None, "situation_instruction": None},
            ],
            "lesson_sections": [
                {"id": "s1", "version_id": "v1", "sort_order": 1, "parent_id": None, "level": 1, "code": "INTRO", "title": "Introduction",
                 "audio_key": "L1/v1/partie-s1.mp3", "audio_text_hash": h("Introduction")},
                {"id": "s2", "version_id": "v2", "sort_order": 1, "parent_id": None, "level": 1, "code": "INTRO", "title": "Introduction",
                 "audio_key": None, "audio_text_hash": None},
                {"id": "t1", "version_id": "w1", "sort_order": 1, "parent_id": None, "level": 1, "code": "I", "title": "Phrase commune",
                 "audio_key": "L2/w1/partie-t1.mp3", "audio_text_hash": h("Première partie : Phrase commune")},
            ],
            "exercises": [],
            # La fiche de la leçon est une copie (le programme n'y lit que le numéro).
            "lessons": [
                {"id": "L1", "number": 1, "title": "COPIE IGNORÉE", "objectives": None, "learning_situation": None, "situation_instruction": None},
                {"id": "L2", "number": 2, "title": "COPIE IGNORÉE", "objectives": None, "learning_situation": None, "situation_instruction": None},
            ],
            "lesson_version_clips": [
                {"version_id": "w1", "part": "titre", "audio_key": "L2/w1/fiche-titre.mp3", "audio_text_hash": h("Leçon 2 : Autre")},
            ],
            # Ancienne table (lecture seule) : son déjà fabriqué pour le titre de L1.
            "lesson_audio_clips": [
                {"lesson_id": "L1", "part": "titre", "audio_key": "L1/fiche/titre.mp3", "audio_text_hash": h("Leçon 1 : Lire le sujet")},
            ],
            "lesson_sentences": [
                {"id": "a1", "section_id": "s1", "sort_order": 1, "text": "Lire le sujet.", "audio_key": "L1/v1/phrase-a1.mp3", "audio_text_hash": h("Lire le sujet.")},
                {"id": "a2", "section_id": "s2", "sort_order": 1, "text": "Lire le sujet.", "audio_key": None, "audio_text_hash": None},
                {"id": "b2", "section_id": "s2", "sort_order": 2, "text": "Phrase nouvelle.", "audio_key": None, "audio_text_hash": None},
                {"id": "c1", "section_id": "t1", "sort_order": 1, "text": "Phrase commune.", "audio_key": None, "audio_text_hash": None},
            ],
            "lesson_examples": [
                {"id": "e2", "section_id": "s2", "sort_order": 1, "text": "Phrase commune.", "audio_key": "L1/v2/vieux.mp3", "audio_text_hash": None},
            ],
        }
        # Un son « Phrase commune. » existe déjà… dans une autre leçon (L9).
        self.tables["lesson_sentences"].append(
            {"id": "z9", "section_id": "autre", "sort_order": 1, "text": "Phrase commune.", "audio_key": "L9/x/phrase-z9.mp3", "audio_text_hash": h("Phrase commune.")}
        )
        self.fichiers = {"L1/v1/phrase-a1.mp3", "L9/x/phrase-z9.mp3", "L1/v2/vieux.mp3", "voix-reference/m-beta.wav",
                         "L1/v1/partie-s1.mp3", "L2/w1/partie-t1.mp3", "L2/w1/fiche-titre.mp3", "L1/fiche/titre.mp3"}
        self.effaces, self.copies = [], []

    def lire(self, table, select, filtres=None):
        rows = self.tables[table]
        f = filtres or {}
        if "status" in f:
            rows = [r for r in rows if r["status"] in f["status"][4:-1].split(",")]
        if f.get("audio_key") == "not.is.null":
            rows = [r for r in rows if r.get("audio_key") and r.get("audio_text_hash")]
        if "id" in f:
            rows = [r for r in rows if r["id"] == f["id"][3:]]
        return [dict(r) for r in rows]

    def lire_parmi(self, table, select, colonne, valeurs):
        return [dict(r) for r in self.tables[table] if r[colonne] in valeurs]

    def existe(self, bucket, chemin):
        return chemin in self.fichiers

    def copier(self, bucket, source, destination):
        self.copies.append((source, destination))
        self.fichiers.add(destination)

    def modifier(self, table, ident, valeurs):
        for r in self.tables[table]:
            if "id" not in r:
                continue
            if r["id"] == ident:
                r.update(valeurs)
                return [dict(r)]
        return []

    def utilise(self, table, cle):
        return any(r.get("audio_key") == cle for r in self.tables[table])

    def inserer_ou_modifier(self, table, valeurs, conflit):
        cles = conflit.split(",")
        for r in self.tables[table]:
            if all(r.get(k) == valeurs.get(k) for k in cles):
                r.update(valeurs)
                return [dict(r)]
        self.tables[table].append(dict(valeurs))
        return [dict(valeurs)]

    def effacer(self, bucket, chemins):
        self.effaces += chemins
        self.fichiers -= set(chemins)


def test_passe_de_reutilisation():
    sb = FauxSupabase()
    bilan = Bilan()
    elements = generer.collecter(sb, REGLES, REGLAGES)
    # fiche de chaque version (le titre de L2 a déjà son son) ; la situation vide n'a pas de son
    assert sorted(e.id for e in elements) == ["a2", "b2", "c1", "e2", "s2", "v1:titre", "v2:objectifs", "v2:titre"]
    fiche = {e.id: e for e in elements if e.genre == "fiche"}
    assert fiche["v2:objectifs"].texte == "Objectifs de la leçon. Nouveaux objectifs."
    assert fiche["v2:objectifs"].chemin.startswith("L1/v2/fiche-objectifs-")
    restants = generer.passe_reutilisation(sb, elements, REGLES, bilan, frozenset())

    # seuls la phrase vraiment nouvelle et les nouveaux objectifs restent à fabriquer
    assert sorted(e.id for e in restants) == ["b2", "v2:objectifs"]
    assert bilan.reutilises == 6
    # le titre reprend le son de l'ancienne table, écrit dans la table des versions, pour chaque version
    clips = {(c["version_id"], c["part"]): c for c in sb.tables["lesson_version_clips"]}
    assert clips[("v1", "titre")]["audio_key"] == "L1/fiche/titre.mp3"
    assert clips[("v2", "titre")]["audio_text_hash"] == h("Leçon 1 : Lire le sujet")
    # l'ancienne table n'est jamais écrite
    assert sb.tables["lesson_audio_clips"] == [
        {"lesson_id": "L1", "part": "titre", "audio_key": "L1/fiche/titre.mp3", "audio_text_hash": h("Leçon 1 : Lire le sujet")}
    ]
    # le titre « Introduction » de la version 2 reprend le son de la version 1 (table des parties)
    assert sb.tables["lesson_sections"][1]["audio_key"] == "L1/v1/partie-s1.mp3"
    assert bilan.par_genre == {"fiche": 2, "partie": 1, "phrase": 2, "exemple": 1}
    phrases = {r["id"]: r for r in sb.tables["lesson_sentences"]}
    # même leçon : le même fichier est désigné, sans copie
    assert phrases["a2"]["audio_key"] == "L1/v1/phrase-a1.mp3"
    assert phrases["a2"]["audio_text_hash"] == h("Lire le sujet.")
    # autre leçon : le fichier est copié sous le chemin de la leçon (droits de lecture)
    assert phrases["c1"]["audio_key"].startswith("L2/w1/phrase-c1-")
    assert ("L9/x/phrase-z9.mp3", phrases["c1"]["audio_key"]) in sb.copies
    exemple = sb.tables["lesson_examples"][0]
    assert exemple["audio_key"].startswith("L1/v2/exemple-e2-")
    # l'ancien fichier de l'exemple n'est plus utilisé : effacé ; les fichiers encore utilisés restent
    assert sb.effaces == ["L1/v2/vieux.mp3"]
    assert "L1/v1/phrase-a1.mp3" in sb.fichiers and "L9/x/phrase-z9.mp3" in sb.fichiers


def test_refaire_ne_reutilise_pas():
    sb = FauxSupabase()
    elements = generer.collecter(sb, REGLES, REGLAGES, frozenset({"a1"}))
    restants = generer.passe_reutilisation(sb, elements, REGLES, Bilan(), frozenset({"a1"}))
    assert "a1" in [e.id for e in restants]


def test_sans_ancienne_table():
    """L'ancienne table des sons de fiche peut avoir disparu : rien ne bloque."""
    sb = FauxSupabase()
    del sb.tables["lesson_audio_clips"]
    elements = generer.collecter(sb, REGLES, REGLAGES)
    restants = generer.passe_reutilisation(sb, elements, REGLES, Bilan(), frozenset())
    assert sorted(e.id for e in restants) == ["b2", "v1:titre", "v2:objectifs", "v2:titre"]


def test_texte_modifie_pendant_la_fabrication():
    """La fiche de la version change pendant le calcul : l'empreinte est remise à vide."""
    sb = FauxSupabase()
    el = next(e for e in generer.collecter(sb, REGLES, REGLAGES) if e.id == "v2:objectifs")
    sb.tables["lesson_versions"][1]["objectives"] = "Encore changés."
    assert generer.appliquer(sb, el, el.chemin, REGLES)
    clip = next(c for c in sb.tables["lesson_version_clips"] if c["version_id"] == "v2" and c["part"] == "objectifs")
    assert clip["audio_key"] == el.chemin and clip["audio_text_hash"] is None


def test_phrases_de_m_beta():
    """Les phrases courtes de M. Beta passent avant les leçons, rangées sous phrases/."""
    sb = FauxSupabase()
    sb.tables["mbeta_phrases"] = [
        {"id": "m1", "moment": "accueil", "text": "Lire le sujet.", "sort_order": 1, "audio_key": None, "audio_text_hash": None},
        {"id": "m2", "moment": "tres_bien", "text": "Très bien !", "sort_order": 2, "audio_key": None, "audio_text_hash": None},
        {"id": "m3", "moment": "bien", "text": "Bien.", "sort_order": 3, "audio_key": "phrases/m3.mp3", "audio_text_hash": h("Bien.")},
    ]
    bilan = Bilan()
    elements = generer.collecter(sb, REGLES, REGLAGES)
    assert [e.id for e in elements[:2]] == ["m1", "m2"]  # avant toutes les leçons ; m3 est déjà prêt
    assert elements[1].chemin.startswith("phrases/m2-") and elements[1].table == "mbeta_phrases"
    restants = generer.passe_reutilisation(sb, elements, REGLES, bilan, frozenset())
    assert "m2" in [e.id for e in restants] and "m1" not in [e.id for e in restants]
    m1 = sb.tables["mbeta_phrases"][0]
    # son d'une leçon copié sous phrases/ (lisible par tous les élèves abonnés)
    assert m1["audio_key"].startswith("phrases/m1-") and ("L1/v1/phrase-a1.mp3", m1["audio_key"]) in sb.copies
    assert bilan.par_genre.get("mbeta") == 1
    assert "phrases des professeurs 1" in bilan.texte()
