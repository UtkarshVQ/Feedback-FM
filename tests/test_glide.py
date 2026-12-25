import numpy as np
import pytest

from app.analysis import SongAnalysis
from app.audio import RATE
from app.glide import bed, render, tempo_curve
from app.transitions import plan


def clicks(bpm, seconds=60, tone=0.0, vocals=((8, 40),), key="C major"):
    """A song that is just a click on every beat, so timing can be measured exactly."""
    n, beat = int(seconds * RATE), 60 / bpm
    audio = np.zeros((n, 2))
    burst = np.random.default_rng(1).standard_normal(int(0.01 * RATE)) * np.linspace(1, 0, int(0.01 * RATE))
    for i in range(int(seconds / beat)):
        at = round(i * beat * RATE)
        audio[at: at + len(burst)] += 0.5 * burst[: n - at, None]
    if tone:
        audio += 0.05 * np.sin(2 * np.pi * tone * np.arange(n) / RATE)[:, None]
    bars = [i * 4 * beat for i in range(int(seconds / beat / 4))]
    a = SongAnalysis(seconds=seconds, start=0, end=seconds, loudness_lufs=-18, gain=1, bpm=bpm, bpm_confidence=0.9, bars=bars, key=key,
                     key_confidence=0.9, vocals=list(vocals), vocal_confidence=0.9, looping=0)
    return audio, audio, a


def click_times(audio):
    level = np.abs(audio).max(axis=1)
    loud = np.flatnonzero(level > 0.12 * level.max())
    return loud[np.insert(np.diff(loud) > 0.1 * RATE, 0, True)] / RATE


@pytest.mark.parametrize("old_bpm, new_bpm", [(120, 120), (100, 128), (128, 90), (87, 174), (174, 86)])
def test_both_songs_share_one_beat_that_glides_between_the_tempos(old_bpm, new_bpm):
    old, new = clicks(old_bpm), clicks(new_bpm)
    t = plan(old[2], new[2])
    mix = render(*old, *new, t)
    expected = np.concatenate([[0], np.cumsum(tempo_curve(t.bars * 4, t.old_bpm, t.new_bpm))])[:-1]
    heard = click_times(mix)
    if new_bpm < old_bpm / 1.6:  # once it takes over, a half-time song only plays every other beat
        checked = [e for i, e in enumerate(expected) if 0 < i < len(expected) - 3 and (i < len(expected) * 0.4 or i % 2 == 0)]
    else:
        checked = expected[1:-3]
    late = [np.abs(heard - e).min() for e in checked]
    assert np.median(late) < 0.012 and max(late) < 0.03  # nobody hears 30ms between two drummers
    gaps = np.diff(expected)
    assert 60 / gaps[0] == pytest.approx(t.old_bpm, rel=0.01) and 60 / gaps[-1] == pytest.approx(t.new_bpm, rel=0.02)
    assert np.abs(np.diff(60 / gaps) / (60 / gaps[1:])).max() < 0.05  # never jumps more than 5% from beat to beat


def test_pitch_glides_so_the_keys_meet():
    old, new = clicks(120, tone=440, key="C major"), clicks(120, tone=440, key="D major")
    t = plan(old[2], new[2])
    assert t.bend in (1, 2, -1)
    mix = render(*old, *new, t)

    def note(audio):
        s = np.abs(np.fft.rfft(audio.mean(axis=1) * np.hanning(len(audio)), 2**18))
        f = np.fft.rfftfreq(2**18, 1 / RATE)
        near = (f > 300) & (f < 600)
        return 12 * np.log2(f[near][s[near].argmax()] / 440)
    assert abs(note(mix[: 2 * RATE])) < 0.15 and abs(note(mix[-2 * RATE:])) < 0.15


def test_songs_that_sing_to_the_very_end_or_die_away_still_have_a_band_to_play():
    old = clicks(120, tone=300, vocals=[(0, 59)])
    old[0][int(56 * RATE):] *= 0.01  # the final chord dies away
    new = clicks(120, tone=300, vocals=[(0.2, 50)])
    t = plan(old[2], new[2])
    assert t.intro_from is None and t.in_at == 0
    mix = render(*old, *new, t)
    level = [np.sqrt((mix[i: i + RATE] ** 2).mean()) for i in range(0, len(mix) - RATE, RATE)]
    assert min(level) > 0.4 * max(level)


def test_instruments_hand_over_one_by_one():
    """Each part of each band is a tone of its own, so it can be found in the mix."""
    def tones(freqs, bpm=120, seconds=40):
        at = np.arange(int(seconds * RATE)) / RATE
        parts = [0.1 * np.sin(2 * np.pi * f * at) for f in freqs]
        band = np.stack([x for x in parts for _ in range(2)], axis=1)
        a = clicks(bpm, seconds)[2]
        return np.stack([sum(parts)] * 2, axis=1), band, a
    old, new = tones((300, 700, 60)), tones((450, 1100, 90))
    mix = render(*old, *new, plan(old[2], new[2]))[:, 0]

    def strength(f, place):
        piece = mix[int(len(mix) * place):][: RATE // 2]
        return abs(np.dot(piece, np.exp(-2j * np.pi * f * np.arange(len(piece)) / RATE)))
    for early, late in ((300, 450), (60, 90)):  # one drummer and one bass at a time
        assert strength(early, 0.35) > 20 * strength(late, 0.35) and strength(late, 0.6) > 20 * strength(early, 0.6)
    assert 0.2 < strength(700, 0.5) / strength(1100, 0.5) < 5  # everything else overlaps
    assert strength(700, 0.05) > 20 * strength(1100, 0.05) and strength(1100, 0.92) > 20 * strength(700, 0.92)


@pytest.mark.parametrize("parts", [None, 2, 6])
def test_music_under_a_talk_segment_steps_back_and_lasts_as_long_as_asked(parts):
    rng = np.random.default_rng(0)
    song = rng.normal(0, 0.1, (40 * RATE, 2))
    a = clicks(120, 40)[2]
    band = None if parts is None else song if parts == 2 else np.concatenate([song / 3] * 3, axis=1)
    out = bed(song, band, a, 30, 25)  # longer than what is left of the song
    assert len(out) == 25 * RATE and out.shape[1] == 2
    level = [np.sqrt((out[int(x * RATE):][:RATE // 4] ** 2).mean()) for x in (0, 3, 24.7)]
    assert level[0] > 4 * level[1] > 8 * level[2]
    if parts:
        assert np.sqrt((out[18 * RATE: 19 * RATE] ** 2).mean()) == pytest.approx(level[1], rel=0.3)  # still going
