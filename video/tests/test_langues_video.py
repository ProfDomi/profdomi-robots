"""Ordre n° 49 — la vidéo : exercice à l'écoute (consigne non écrite), prononciation, balises de langue retirées."""
from video.sequence import ECOUTE_BIEN, sequence


def _entree(**x):
    ex = {"id": "x1", "version_id": "v1", "after_section_id": None, "type": "application", "statement": "A : Where is the station?", "sort_order": 1, "audio_key": "k", "audio_text_hash": "h", **x}
    return {
        "lesson": {"number": 1, "title": "Directions", "objectives": None, "learning_situation": None, "situation_instruction": None},
        "sections": [{"id": "s1", "version_id": "v1", "parent_id": None, "code": "I", "title": "Form", "level": 1, "sort_order": 1, "audio_key": "k", "audio_text_hash": "h"}],
        "sentences": [{"id": "p1", "section_id": "s1", "sort_order": 1, "text": "Le [[en:present perfect]] se forme avec [[en:have]].", "audio_key": "k", "audio_text_hash": "h"}],
        "examples": [], "exercises": [ex], "clips": [],
    }


def test_exercice_a_l_ecoute_et_balises():
    etapes = sequence(_entree(audio_only=True))
    textes = {e.kind: e.text for e in etapes if e.text}
    assert textes["exercise"] == f"Exercice d'application. {ECOUTE_BIEN}"
    assert "station" not in textes["exercise"]
    assert textes["sentence"] == "Le present perfect se forme avec have."


def test_exercice_de_prononciation():
    etapes = sequence(_entree(type="prononciation", statement="I have eaten."))
    assert [e.text for e in etapes if e.kind == "exercise"] == ["Exercice de prononciation. I have eaten."]
