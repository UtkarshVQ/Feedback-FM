import pytest

from app.models import StationState, StationType
from app.rules_parser import parse
from app.state import apply_patch

BASE = StationState(genre="lo-fi hip hop", bpm=78, key="F major", moods=("relaxed",),
                    instruments=("electric piano", "drums", "upright bass"), station_type="instrumental")
SINGING = StationState(station_type="vocal")


def after(text, state=BASE):
    result = parse(text, state)
    return apply_patch(state, result.patch)[0], result


@pytest.mark.parametrize("text, banned, wanted", [
    ("no horns", ["horns"], []),
    ("no more horns please", ["horns"], []),
    ("No horns, more Rhodes", ["horns"], ["electric piano"]),
    ("no horns or bass", ["horns", "bass"], []),
    ("no horns, bass or guitar", ["horns", "bass", "guitar"], []),
    ("lose the organ and add some sax", ["organ"], ["saxophone"]),
    ("no guitar, piano instead", ["guitar"], ["piano"]),
    ("I don't want any guitar", ["guitar"], []),
    ("get rid of the synth pads", ["synth pads"], []),
])
def test_exclusions(text, banned, wanted):
    state, _ = after(text)
    assert set(banned) == set(state.exclusions)
    assert set(wanted) <= set(state.instruments)
    assert not set(banned) & set(state.instruments)


@pytest.mark.parametrize("text", ["no drums", "make it beatless"])
def test_drums_are_turned_down_not_banned(text):
    state, result = after(text)
    assert "drums" not in state.instruments and state.exclusions == ()
    assert "always keeps some kind of beat" in result.notes[0]


@pytest.mark.parametrize("text, genre", [
    ("some chill rap", "chill rap"), ("liquid dnb please", "drum and bass"), ("play neurofunk", "heavy drum and bass"),
    ("commercial metal", "metal"), ("alternative rock", "rock"), ("lo-fi hip hop", "lo-fi hip hop"), ("hip hop", "chill rap"),
])
def test_newer_genres(text, genre):
    assert after(text)[0].genre == genre


def test_less_is_not_a_ban():
    state, _ = after("less drums")
    assert "drums" not in state.instruments and "drums" not in state.exclusions


def test_exclusion_survives_a_genre_change_and_can_be_lifted():
    state, _ = after("no horns")
    state, _ = after("switch to funk", state)
    assert state.genre == "funk" and "horns" not in state.instruments
    state, _ = after("bring back the horns", state)
    assert "horns" in state.instruments and state.exclusions == ()


@pytest.mark.parametrize("text, low, high", [
    ("faster", 85, 95), ("a bit faster", 80, 85), ("much faster", 95, 110), ("this is too fast", 60, 72),
    ("too slow", 85, 95), ("slow it down a little", 70, 77), ("120 bpm", 120, 120), ("make it 900 bpm", 200, 200),
])
def test_tempo(text, low, high):
    assert low <= after(text)[0].bpm <= high


@pytest.mark.parametrize("text, key", [
    ("in A minor", "A minor"), ("switch to f# minor", "F# minor"), ("key of G", "G major"), ("make it minor", "F minor"),
    ("play it in Bb major", "Bb major"), ("just a minor change", "F major"), ("I'm in a good mood", "F major"),
])
def test_key(text, key):
    assert after(text)[0].key == key


@pytest.mark.parametrize("text, genre", [
    ("play some funk", "funk"), ("something like drum and bass", "drum and bass"), ("bossa nova please", "bossa nova"),
    ("lofi beats", "lo-fi hip hop"), ("not jazz, more techno", "techno"),
])
def test_genre(text, genre):
    assert after(text)[0].genre == genre


def test_drum_and_bass_is_not_a_request_for_instruments():
    assert parse("no drum and bass", BASE).patch.exclude == ["drum and bass"]


@pytest.mark.parametrize("start, text, expected", [
    (BASE, "add vocals", StationType.vocal), (SINGING, "no vocals", StationType.instrumental),
    (SINGING, "instrumental only", StationType.instrumental), (BASE, "go unhinged", StationType.unhinged),
    (SINGING, "no singing please", StationType.instrumental), (BASE, "no vocals", StationType.instrumental),
])
def test_station_type(start, text, expected):
    assert after(text, start)[0].station_type is expected


def test_topic_turns_on_singing_and_is_not_read_as_instructions():
    state, _ = after("sing a song about my cat's sad piano recital")
    assert state.topics == ("my cat's sad piano recital",)
    assert state.has_vocals and "piano" not in state.instruments and "sad" not in state.moods


def test_clean_mode():
    assert after("keep it clean")[0].clean_mode
    assert not after("add clean guitar")[0].clean_mode


@pytest.mark.parametrize("text", ["faster but slower", "more drums and no drums", "add vocals but no singing"])
def test_contradictions_change_nothing_and_are_explained(text):
    state, result = after(text)
    assert state == BASE and result.notes


@pytest.mark.parametrize("text", ["make it better", "hmm", "", "🎷", "I had toast today"])
def test_vague_requests_ask_for_more(text):
    state, result = after(text)
    assert state == BASE and result.notes and not result.understood


def test_opposite_moods_replace_each_other():
    state, _ = after("make it energetic")
    assert "energetic" in state.moods and "relaxed" not in state.moods


def test_the_sentence_from_the_plan():
    state, _ = after("slower, no drums, more Rhodes")
    assert state.bpm < 78 and "drums" not in state.instruments and "electric piano" in state.instruments


@pytest.mark.parametrize("text, action", [
    ("undo", "undo"), ("Undo that!", "undo"), ("more like this", "more_like_this"), ("I love this song", "more_like_this"),
    ("keep this vibe", "keep_vibe"), ("skip", "skip"), ("next song please", "skip"),
])
def test_station_commands(text, action):
    result = parse(text, BASE)
    assert result.action == action and result.understood


def test_a_command_with_a_change_is_a_change():
    result = parse("more like this but faster", BASE)
    assert result.action is None and result.patch.tempo_factor > 1


def test_comedy_is_its_own_station():
    funny, _ = after("play some comedy songs", SINGING)
    assert funny.station_type is StationType.unhinged
    assert after("back to normal songs", funny)[0].station_type is StationType.vocal
    assert after("no more comedy", funny)[0].station_type is StationType.vocal
