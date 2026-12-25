import pytest

from app.analysis import SongAnalysis
from app.transitions import MAX_OUTRO_S, key_distance, plan_fade, plan_talk


def song(bpm=120, key="C major", vocals=((10, 40), (50, 80)), end=100.0, **kw):
    bar = 240 / bpm
    return SongAnalysis(**{**dict(seconds=end + 3, start=0, end=end, loudness_lufs=-15, gain=1, bpm=bpm, bpm_confidence=0.9,
                                  bars=[i * bar for i in range(int(end / bar))], key=key, key_confidence=0.6, vocals=list(vocals),
                                  vocal_confidence=0.8, looping=0), **kw})


def test_a_finished_song_leaves_on_a_bar_line_right_after_the_last_word():
    old = song(vocals=[(10, 50)])
    t = plan_talk(old, song(bpm=100))
    assert t.out_at in old.bars and 50 <= t.out_at <= 50 + MAX_OUTRO_S


def test_instrumentals_leave_before_they_die_away():
    old = song(vocals=[], vocal_confidence=1)
    assert old.end - 18 <= plan_talk(old, song()).out_at <= old.end - 8


@pytest.mark.parametrize("asked_at, leaves_at", [
    (36, 40),     # a break in the singing is coming
    (42, 42),     # already in a break
    (55, 56),     # the next break is too far off, so go on the next bar
    (90, 90),     # after the singing
])
def test_a_correction_leaves_at_the_next_break_or_soon_after(asked_at, leaves_at):
    assert plan_talk(song(vocals=((10, 40), (50, 88))), song(), leave_after=asked_at).out_at == pytest.approx(leaves_at)


@pytest.mark.parametrize("asked, gets", [(0, 0.03), (4, 4), (12, 12), (99, 12)])
def test_the_crossfade_is_as_long_as_the_listener_wants(asked, gets):
    t = plan_fade(song(), song(), fade_s=asked)
    assert t.fade_s == gets and t.out_at == pytest.approx(100 - gets)
    assert plan_fade(song(end=15), song(), fade_s=12).fade_s == 5  # never most of a short song


def test_leaving_in_the_middle_is_never_a_hard_cut():
    t = plan_fade(song(), song(), leave_after=42, fade_s=0)
    assert t.out_at == 42 and t.fade_s == 1


def test_keys():
    assert key_distance("C major", "A minor") == 0
    assert key_distance("C major", "G major") == key_distance("Bb major", "F major") == 1
    assert key_distance("C major", "F# major") == 6
