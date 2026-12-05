import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("lameenc")

from mbeta.synthese import en_mp3  # noqa: E402


def test_mp3_mono_24khz_48kbps(tmp_path):
    sr = 24000
    t = np.arange(sr * 2) / sr
    son = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    donnees = en_mp3(son, sr, tmp_path / "essai.mp3", 48, 24000)
    assert (tmp_path / "essai.mp3").exists()
    # environ 2 s à 48 kbit/s ≈ 12 Ko
    assert 8_000 < len(donnees) < 16_000
    # en-tête MP3 (trame MPEG-2 couche III, 24 kHz)
    debut = donnees.find(b"\xff")
    assert debut >= 0 and donnees[debut + 1] & 0xE0 == 0xE0
