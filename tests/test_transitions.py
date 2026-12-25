import pytest

from app.analysis import SongAnalysis
from app.models import StationState
from app.transitions import MAX_OUTRO_S, is_big_change, key_distance, plan, rj_windows


def song(bpm=120, key="C major", vocals=((10, 40), (50, 80)), end=100.0, **kw):
    bar = 240 / bpm
    return SongAnalysis(**{**dict(seconds=end + 3, start=0, end=end, loudness_lufs=-15, gain=1, bpm=bpm, bpm_confidence=0.9,
                                  bars=[i * bar for i in range(int(end / bar))], key=key, key_confidence=0.6, vocals=list(vocals),
                                  vocal_confidence=0.8, looping=0), **kw})


def silent_during(song_, a, b):
    return all(b <= x or a >= y for x, y in song_.vocals)


def test_similar_songs_blend_outside_the_singing_with_bars_lined_up():
    old, new = song(), song(bpm=122, key="A minor")
    t = plan(old, new)
    assert t.kind == "blend" and t.out_at in old.bars and t.in_at in new.bars
    assert silent_during(old, t.out_at, t.out_at + t.fade_s) and silent_during(new, t.in_at, t.in_at + t.fade_s * t.speed)
    assert t.out_at + t.fade_s <= old.end + 0.2
    assert new.bpm * t.speed == pytest.approx(old.bpm, abs=0.1)


@pytest.mark.parametrize("old, new, reason", [
    (song(), song(bpm_confidence=0.2), "tempo"), (song(key_confidence=0.05), song(), "key"),
    (song(), song(vocals=[(0, 100)], vocal_confidence=0), "singing"), (song(), song(bpm=100), "tempos"),
    (song(), song(key="F# major"), "clash"), (song(vocals=[(10, 99.5)]), song(), "no room"),
    (song(), song(vocals=[(0.5, 90)]), "no room"), (song(), song(bars=[]), "no room"),
])
def test_everything_else_is_a_wash_after_the_singing(old, new, reason):
    t = plan(old, new)
    assert t.kind == "wash" and reason in t.why
    assert t.out_at >= min(old.vocals[-1][1], old.end - 2) and t.out_at < old.end
    assert 0 < t.enter_after < t.fade_s  # the songs always overlap: no silence


def test_big_changes_are_washes_even_when_the_beats_match():
    assert plan(song(), song(), big_change=True).kind == "wash"


@pytest.mark.parametrize("asked_at, leaves_at", [
    (25, 40.3),   # a break is coming within 20 seconds
    (42, 42),     # already in a break
    (55, 56),     # the next break is too far off, so go on the next bar
    (95, 95),     # in the outro
])
def test_a_correction_leaves_at_the_next_break_or_soon_after(asked_at, leaves_at):
    assert plan(song(), song(), big_change=True, leave_after=asked_at).out_at == pytest.approx(leaves_at)


def test_a_small_correction_blends_in_the_next_break():
    t = plan(song(), song(), leave_after=39)
    assert t.kind == "blend" and 40 <= t.out_at < 50


def test_half_time_counts_as_matching():
    assert plan(song(bpm=87), song(bpm=174)).kind == "blend"


def test_keys():
    assert key_distance("C major", "A minor") == 0
    assert key_distance("C major", "G major") == key_distance("Bb major", "F major") == 1
    assert key_distance("C major", "F# major") == 6


def test_big_change():
    s = StationState()
    assert is_big_change(s, s.model_copy(update={"genre": "metal"}))
    assert not is_big_change(s, s.model_copy(update={"bpm": s.bpm + 5}))


def test_the_rj_stays_off_the_singing():
    s = song()
    assert len(rj_windows(s)) == 3 and all(silent_during(s, *w) for w in rj_windows(s))
    assert rj_windows(song(vocal_confidence=0)) == []


def test_long_intros_are_skipped_into():
    t = plan(song(), song(bpm=100, vocals=[(30, 80)]))
    assert 18 <= t.in_at < 30 and t.in_at in song(bpm=100).bars
    assert plan(song(), song(bpm=100)).in_at == 0


def test_long_outros_are_cut_short():
    old = song(vocals=[(10, 50)])
    for new in (song(), song(bpm=100)):
        assert plan(old, new).out_at <= 50 + MAX_OUTRO_S
    instrumental = song(vocals=[], vocal_confidence=1)
    assert plan(instrumental, song(bpm=100)).out_at == instrumental.end - 6
