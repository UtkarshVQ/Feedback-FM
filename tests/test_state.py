import pytest
from pydantic import ValidationError

from app.genres import GENRES
from app.models import StatePatch, StationState, StationType, normalise_key
from app.prompts import style_prompt
from app.state import apply_patch


def test_empty_patch_is_not_a_new_revision():
    s = StationState()
    assert apply_patch(s, StatePatch()) == (s, [])
    assert apply_patch(s, StatePatch(genre=s.genre, bpm=s.bpm)) == (s, [])


def test_changes_bump_the_revision_and_are_explained():
    s, changes = apply_patch(StationState(), StatePatch(bpm=90, exclude=["bass"]))
    assert s.revision == 1
    assert "tempo: 116 → 90 BPM" in changes and "never play: bass" in changes


def test_unmentioned_things_stay():
    old = StationState(topics=("cats",), clean_mode=True)
    new, _ = apply_patch(old, StatePatch(bpm=90))
    assert new.model_dump(exclude={"bpm", "revision"}) == old.model_dump(exclude={"bpm", "revision"})


def test_explicit_values_beat_genre_defaults():
    s, _ = apply_patch(StationState(), StatePatch(genre="funk", bpm=95, key="G major"))
    assert (s.genre, s.bpm, s.key) == ("funk", 95, "G major")


def test_unknown_genre_is_accepted():
    s, _ = apply_patch(StationState(), StatePatch(genre="Balkan Brass"))
    assert s.genre == "balkan brass" and s.bpm == 116


def test_a_ban_beats_a_request_in_the_same_patch():
    s, _ = apply_patch(StationState(), StatePatch(add_instruments=["bass"], exclude=["bass"]))
    assert "bass" in s.exclusions and "bass" not in s.instruments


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


def test_the_station_sings_unless_told_otherwise():
    assert StationState().has_vocals


def test_drums_cannot_be_banned():
    s, _ = apply_patch(StationState(), StatePatch(exclude=["drums"]))
    assert "drums" not in s.instruments and s.exclusions == ()


@pytest.mark.parametrize("name", GENRES)
def test_every_genre_makes_a_usable_station(name):
    s, _ = apply_patch(StationState(genre="none"), StatePatch(genre=name))
    assert s.genre == name and GENRES[name].voice in style_prompt(s)
    instrumental = s.model_copy(update={"station_type": StationType.instrumental})
    assert style_prompt(instrumental).startswith("instrumental") and GENRES[name].voice not in style_prompt(instrumental)


def test_the_instrument_in_front():
    state, changes = apply_patch(StationState(), StatePatch(lead="banjo", singer="woman"))
    assert state.lead == "banjo" and "banjo" in state.instruments and "singer: a woman" in changes
    prompt = style_prompt(state)
    assert prompt.startswith("banjo solo, ") and "Prominent banjo melody" in prompt and "female lead vocal" in prompt
    assert apply_patch(state, StatePatch(exclude=["banjo"]))[0].lead == ""
    assert apply_patch(state, StatePatch(lead="none"))[0].lead == ""
    assert apply_patch(state, StatePatch(genre="jazz"))[0].singer == "any"
