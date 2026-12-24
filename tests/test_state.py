import pytest
from pydantic import ValidationError

from app.models import StatePatch, StationState, normalise_key
from app.state import apply_patch


def test_empty_patch_is_not_a_new_revision():
    s = StationState()
    assert apply_patch(s, StatePatch()) == (s, [])
    assert apply_patch(s, StatePatch(genre=s.genre, bpm=s.bpm)) == (s, [])


def test_changes_bump_the_revision_and_are_explained():
    s, changes = apply_patch(StationState(), StatePatch(bpm=90, exclude=["drums"]))
    assert s.revision == 1
    assert "tempo: 78 → 90 BPM" in changes and "never play: drums" in changes


def test_unmentioned_things_stay():
    old = StationState(topics=("cats",), clean_mode=True)
    new, _ = apply_patch(old, StatePatch(bpm=90))
    assert new.model_dump(exclude={"bpm", "revision"}) == old.model_dump(exclude={"bpm", "revision"})


def test_explicit_values_beat_genre_defaults():
    s, _ = apply_patch(StationState(), StatePatch(genre="funk", bpm=95, key="G major"))
    assert (s.genre, s.bpm, s.key) == ("funk", 95, "G major")


def test_unknown_genre_is_accepted():
    s, _ = apply_patch(StationState(), StatePatch(genre="Balkan Brass"))
    assert s.genre == "balkan brass" and s.bpm == 78


def test_a_ban_beats_a_request_in_the_same_patch():
    s, _ = apply_patch(StationState(), StatePatch(add_instruments=["drums"], exclude=["drums"]))
    assert "drums" in s.exclusions and "drums" not in s.instruments


def test_lists_stay_bounded():
    s = StationState()
    for i in range(20):
        s, _ = apply_patch(s, StatePatch(add_topics=[f"t{i}"], add_moods=[f"m{i}"], add_instruments=[f"i{i}"]))
    assert len(s.topics) <= 5 and len(s.moods) <= 3 and len(s.instruments) <= 6
    assert "t19" in s.topics


def test_bad_keys_are_rejected():
    assert normalise_key("bb min") == "Bb minor"
    with pytest.raises((ValueError, ValidationError)):
        StationState(key="H major")
