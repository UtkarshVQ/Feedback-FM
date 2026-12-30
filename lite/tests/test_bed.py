import numpy as np
import pytest

from app.analysis import SongAnalysis
from app.audio import RATE
from app.bed import bed


@pytest.mark.parametrize("parts", [None, 2, 6])
def test_music_under_a_talk_segment_steps_back_and_lasts_as_long_as_asked(parts):
    rng = np.random.default_rng(0)
    song = rng.normal(0, 0.1, (40 * RATE, 2))
    a = SongAnalysis(seconds=40, start=0, end=40, loudness_lufs=-18, gain=1, bpm=120, bpm_confidence=0.9, bars=[i * 2 for i in range(20)], key="C major",
                     key_confidence=0.9, vocals=[(8, 30)], vocal_confidence=0.9, looping=0)
    band = None if parts is None else song if parts == 2 else np.concatenate([song / 3] * 3, axis=1)  # six: saved by an older version
    out = bed(song, band, a, 30, 25)  # longer than what is left of the song
    assert len(out) == 25 * RATE and out.shape[1] == 2
    level = [np.sqrt((out[int(x * RATE):][:RATE // 4] ** 2).mean()) for x in (0, 3, 24.7)]
    assert level[0] > 4 * level[1] > 8 * level[2]
    if parts:
        assert np.sqrt((out[18 * RATE: 19 * RATE] ** 2).mean()) == pytest.approx(level[1], rel=0.3)  # still going
