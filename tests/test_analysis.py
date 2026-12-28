import numpy as np
import pytest

from app.analysis import LyricLine, analyse, heard_vocals, loudness, snap_lines, sung_lines
from app.audio import RATE
from app.models import SongRequest, StationState
from app.providers.mock_music import render


@pytest.mark.parametrize("bpm, key", [(92, "G major"), (128, "A minor"), (174, "F minor")])
def test_measures_the_mock_band(bpm, key):
    audio, spans = render(SongRequest(state=StationState(bpm=bpm, key=key), seconds=45, seed=2))
    # Told a tempo 5% out, it must still find the real one
    a = analyse(audio, expected_bpm=bpm * 1.05, known_vocals=spans)
    assert a.bpm == pytest.approx(bpm, rel=0.015) and a.bpm_confidence > 0.6
    bar = 240 / bpm
    off = [abs(b / bar - round(b / bar)) for b in a.bars]
    assert np.median(off) < 0.05  # the mock's bars start at 0
    assert a.end < a.seconds - 1 and a.gaps(2)


def test_noise_and_silence_are_not_trusted():
    noise = np.random.default_rng(0).standard_normal((20 * RATE, 2)) * 0.1
    a = analyse(noise)
    assert a.bpm_confidence < 0.6 and a.key_confidence < 0.2
    silent = analyse(np.zeros((5 * RATE, 2)))
    assert silent.bpm_confidence == 0 and np.isfinite(silent.gain)


def test_loudness_matches_the_standard_and_is_evened_out():
    t = np.arange(5 * RATE) / RATE
    tone = np.stack([np.sin(2 * np.pi * 997 * t)] * 2, axis=1)
    assert loudness(tone) == pytest.approx(0.0, abs=0.2)  # full-scale 997Hz in both channels
    quiet, loud = (analyse(render(SongRequest(state=StationState(), seconds=20))[0] * g) for g in (0.5, 1.0))
    assert quiet.gain * 0.5 == pytest.approx(loud.gain, rel=0.02)


def test_singing_is_found_and_lyric_lines_shrink_to_it():
    lines = [LyricLine(text=t, start=a, end=b) for t, a, b in
             [("[Verse 1]", 0, 8), ("Hello", 8, 10), ("again", 10.5, 12), ("[Instrumental]", 12, 20), ("bye", 20, 22)]]
    assert [x.text for x in sung_lines(lines)] == ["Hello", "again", "bye"]
    levels = [-65.0] * 90 + [-20.0] * 30 + [-65.0] * 90 + [-22.0] * 10
    vocals, sure = heard_vocals(levels)
    assert vocals == [(9, 12), (21, 22)] and sure == 1
    assert [(x.start, x.end) for x in snap_lines(sung_lines(lines), vocals)] == [(9, 10), (10.5, 12), (21, 22)]


def test_faint_leakage_is_not_singing():
    assert heard_vocals([-62.0, -58.0, -55.0] * 100)[0] == []


def test_a_vocal_song_without_measurements_is_not_trusted():
    a = analyse(render(SongRequest(state=StationState(), seconds=10))[0])
    assert a.vocal_confidence == 0 and a.gaps(1) == []


def test_lost_words_are_noticed():
    from app.analysis import LyricLine, lost_words
    line = lambda i, s: LyricLine(text="walking all the way back home again", start=i, end=i + s)  # noqa: E731
    fine = [line(i * 4, 3) for i in range(20)]
    assert not lost_words(fine) and not lost_words([*fine[:-3], *(line(70 + i, 0.3) for i in range(3))])
    assert lost_words([*fine[:-6], *(line(70 + i, 0.3) for i in range(6))])  # the last lines crammed into an instant
    assert lost_words([*fine, line(80, 50)])  # one line held over half a minute of made-up singing
