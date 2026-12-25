import pytest

from app.analysis import SongAnalysis
from app.transitions import MAX_OUTRO_S, key_distance, meeting_tempo, plan


def song(bpm=120, key="C major", vocals=((10, 40), (50, 80)), end=100.0, **kw):
    bar = 240 / bpm
    return SongAnalysis(**{**dict(seconds=end + 3, start=0, end=end, loudness_lufs=-15, gain=1, bpm=bpm, bpm_confidence=0.9,
                                  bars=[i * bar for i in range(int(end / bar))], key=key, key_confidence=0.6, vocals=list(vocals),
                                  vocal_confidence=0.8, looping=0), **kw})


def test_a_finished_song_leaves_on_a_bar_line_right_after_the_last_word():
    old = song(vocals=[(10, 50)])
    t = plan(old, song(bpm=100))
    assert t.out_at in old.bars and 50 <= t.out_at <= 50 + MAX_OUTRO_S


def test_instrumentals_leave_before_they_die_away():
    old = song(vocals=[], vocal_confidence=1)
    assert old.end - 18 <= plan(old, song()).out_at <= old.end - 8


@pytest.mark.parametrize("asked_at, leaves_at", [
    (36, 40),     # a break in the singing is coming
    (42, 42),     # already in a break
    (55, 56),     # the next break is too far off, so go on the next bar
    (90, 90),     # after the singing
])
def test_a_correction_leaves_at_the_next_break_or_soon_after(asked_at, leaves_at):
    assert plan(song(vocals=((10, 40), (50, 88))), song(), leave_after=asked_at).out_at == pytest.approx(leaves_at)


def test_a_real_intro_is_used_and_ends_when_the_glide_does():
    new = song(bpm=100, vocals=[(30, 80)])
    t = plan(song(), new)
    assert all(min(abs(x - b) for b in new.bars) < 0.002 for x in (t.intro_from, t.in_at)) and t.in_at <= 30
    assert t.in_at - t.intro_from == pytest.approx(t.bars * 240 / 100)


@pytest.mark.parametrize("confidence", [0, 1])
def test_an_instrumental_is_joined_near_its_start(confidence):
    t = plan(song(), song(vocals=[], vocal_confidence=confidence))
    assert t.intro_from == 0 and 10 < t.in_at < 22


def test_a_song_that_starts_singing_at_once_is_played_from_the_top():
    t = plan(song(), song(vocals=[(0.5, 90)]))
    assert t.intro_from is None and t.in_at == 0


@pytest.mark.parametrize("old, new, meets_at", [(87, 174, 87), (174, 86, 172), (128, 90, 90), (100, 128, 128), (70, 140, 70), (165, 85, 170)])
def test_half_and_double_time_only_when_clearly_closer(old, new, meets_at):
    assert meeting_tempo(old, new) == meets_at


@pytest.mark.parametrize("old, new, bend", [("C major", "A minor", 0), ("C major", "G major", 0), ("C major", "D major", 2), ("C major", "F# major", 1)])
def test_keys_are_bent_as_little_as_possible(old, new, bend):
    t = plan(song(key=old), song(key=new))
    assert abs(t.bend) <= abs(bend) and key_distance(old, new, t.bend) <= 1
    assert plan(song(key=old, key_confidence=0.05), song(key=new)).bend == 0  # never on a guess


@pytest.mark.parametrize("bpm", [60, 84, 116, 140, 174])
def test_glides_last_about_a_quarter_of_a_minute(bpm):
    assert 11 <= plan(song(bpm=bpm), song(bpm=bpm + 10)).seconds <= 21


def test_keys():
    assert key_distance("C major", "A minor") == 0
    assert key_distance("C major", "G major") == key_distance("Bb major", "F major") == 1
    assert key_distance("C major", "F# major") == 6
