import pytest

from app.models import Context, StationState, StationType
from app.rules_parser import parse
from app.state import apply_patch
from app.titles import only_compared, song_to_match, song_to_play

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


# ---- messages a real listener sent that used to go wrong ----

@pytest.mark.parametrize("text, bpm", [("keep tempo at 75", 75), ("tempo should be 75", 75), ("set the bpm to 90", 90), ("techno at 140", 140)])
def test_tempo_in_other_words(text, bpm):
    assert after(text)[0].bpm == bpm


def test_slow_and_fast_as_descriptions():
    fast = SINGING.model_copy(update={"bpm": 165})
    assert after("but keep it slow", fast)[0].bpm <= 90
    assert after("something fast", BASE)[0].bpm >= 125
    assert "already slow" in after("keep it slow", BASE)[1].notes[0]


def test_an_artist_becomes_a_sound_never_a_name():
    state, result = after("i want some daft punk vibes", SINGING)
    assert state.genre == "french house" and "vocoder" in state.instruments and state.bpm < 130
    assert "daft" not in state.model_dump_json().lower() and "don't copy" in result.notes[0]
    assert after("daft punk but keep it slow", SINGING)[0].bpm <= 90
    assert after("play some punk", SINGING)[0].genre == "pop punk"


@pytest.mark.parametrize("text", ["have some more vocoder in the songs too", "vocoder should be used as instruments", "use vocoder vocals", "try using vocoder"])
def test_vocoder(text):
    assert "vocoder" in after(text, SINGING)[0].instruments


def test_wishes_about_the_writing():
    state, result = after("give me some more of this but the lyrics should rhyme with some more complexity", SINGING)
    assert result.action == "more_like_this" and state.lyric_style == ("rhyme with some more complexity",)
    assert after("the lyrics should rhyme with some more complexity", SINGING)[0].lyric_style


SHOW = Context(queue=["Sold the Boat", "Slow Week", "Wrong Umbrella"], songs=["Who Ate My Leftovers", "Sold the Boat", "Slow Week", "Loose Change"])


@pytest.mark.parametrize("text, action, target", [
    ("pause", "pause", None), ("stop", "pause", None), ("hold on a second", "pause", None), ("play", "resume", None), ("keep going", "resume", None),
    ("save this song", "save", None), ("play leftovers", "play", "Who Ate My Leftovers"), ("play who ate my left overs again", "play", "Who Ate My Leftovers"),
    ("remove the second one", "remove", "Slow Week"), ("remove wrong umbrella", "remove", "Wrong Umbrella"), ("skip the next one", "remove", "Sold the Boat"),
    ("i want luna", "host", "luna"), ("give me both", "host", "both"),
])
def test_commands_about_songs_and_hosts(text, action, target):
    result = parse(text, SINGING, SHOW)
    assert (result.action, result.target) == (action, target)


@pytest.mark.parametrize("text", ["play some metal", "play jazz", "remove the drums", "stop the drums", "play something happy"])
def test_ordinary_requests_are_not_mistaken_for_titles(text):
    assert parse(text, SINGING, SHOW).action is None


def test_songs_that_pick_on_people_are_refused():
    result = parse("sing about how I want to humiliate my boss Dave", SINGING)
    assert not result.understood and "real people" in result.notes[0]


@pytest.mark.parametrize("text, lead, singer", [
    ("sax solo please", "saxophone", None), ("put the banjo up front", "banjo", None), ("lead guitar", "guitar", None), ("no guitar solo", None, None),
    ("I want a female singer", None, "woman"), ("male vocals", None, "man"), ("make it a duet", None, "duet"), ("with a gospel choir", None, "choir"), ("no female vocals", None, None)])
def test_who_is_in_front_and_who_sings(text, lead, singer):
    patch = parse(text, StationState()).patch
    assert (patch.lead, patch.singer) == (lead, singer)


def test_the_rj_and_own_stations():
    asked = lambda text: (lambda m: (m.action, m.target))(parse(text, StationState(), Context(stations=["Rainy Porch"])))  # noqa: E731
    assert asked("turn off the rj") == ("rj", "off") and asked("mute luna") == ("rj", "muted") and asked("bring back the hosts") == ("rj", "on")
    assert asked("play my station rainy porch") == asked("switch to Rainy Porch") == ("station", "Rainy Porch")


def test_changing_your_mind_and_dropping_a_subject():
    assert parse("switch to jazz, no wait, metal", BASE).patch.genre == "metal" and parse("put it back how it was", BASE).action == "undo"
    about = StationState(topics=("trucks", "rain"))
    patch = parse("forget the trucks, sing about my cat", about).patch
    assert patch.remove_topics == ["trucks"] and patch.add_topics == ["my cat"]
    assert parse("no more drums", about).patch.remove_topics == []
    patch = parse("slower, no synth, and a woman singing about the sea", SINGING).patch
    assert (patch.singer, patch.add_topics, patch.exclude) == ("woman", ["the sea"], ["synth"])


def test_the_backup_rules_keep_understanding_most_of_the_difficult_messages():
    """The 40 messages the station is judged by: see evaluation/."""
    from evaluation.corrections import CASES, STATIONS, failures
    passed = 0
    for _, station, text, _, check in CASES:
        before, m = STATIONS[station], parse(text, STATIONS[station])
        new = apply_patch(before, m.patch)[0].model_copy(update={"revision": 0})
        passed += not failures(check, before, new, m, " ".join(m.notes))
    assert passed >= 28  # vague ones need the AI


TITLES = ["Dead Battery", "Dust on the Needle", "Deep End", "Slow Week (Late Mix)"]


@pytest.mark.parametrize("text, like, play", [
    ("play music that is similar to Dead Battery", "Dead Battery", None),
    ("play dead battery and songs of that exact vibe from thereon", "Dead Battery", "Dead Battery"),
    ("these songs are nowhere like Dead Battery, what's going on", "Dead Battery", None),
    ("why you playing me jazz, play me songs like Dead Battery. matter of fact play dead battery while you look", "Dead Battery", "Dead Battery"),
    ("more like slow week", "Slow Week (Late Mix)", None),
    ("don't play anything like Dead Battery", None, None),
    ("don't play Dead Battery", None, None),
    ("play Deep End", None, "Deep End"),
    ("more like this", None, None),
    ("songs about a dead phone", None, None),
])
def test_a_song_to_go_by_or_to_play(text, like, play):
    assert (song_to_match(text, TITLES), song_to_play(text, TITLES)) == (like, play)


def test_a_song_named_only_to_compare():
    assert only_compared("play music that is similar to Dead Battery", "Dead Battery") and only_compared("songs like dead battery but slower", "Dead Battery")
    assert not only_compared("throw on dead battery, then more like dead battery", "Dead Battery") and not only_compared("play it", "Dead Battery")
