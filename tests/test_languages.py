"""What songs are sung in, and that there is always a way back to English."""

import json
import random

import pytest

from app import languages
from app.library import Library, SavedTrack
from app.models import Context, StatePatch, StationState
from app.providers.base import ProviderError
from app.rules_parser import parse
from app.state import apply_patch
from test_gemini import GOOD, gemini, said
from test_station import make  # noqa: F401

HINDI = StationState(genre="desi hip-hop", language="Hindi")


@pytest.mark.parametrize("text, now, wanted", [
    ("stop giving me hindi lyrics, i want english from now", "Hindi", ""), ("i want english lyrics not HINDI", "Hindi", ""), ("lets get back to english but keeping the vibe a bit", "Hindi", ""),
    ("don\u2019t play hindi lyrics", "Hindi", ""), ("no more hindi", "Hindi", ""), ("switch from hindi to english", "Hindi", ""), ("can the lyrics be in hindi instead i want it to be like that", "", "Hindi"),
    ("hindi instead of english", "", "Hindi"), ("rap in punjabi", "Hindi", "Punjabi"), ("no hindi", "", None), ("play some jazz", "Hindi", None), ("something in french house style", "", None),
    ("a song about learning to speak in french", "", None), ("why is it in hindi", "", None), ("spanish guitar up front", "", None), ("an english accent", "", None)])
def test_what_a_message_asks_for(text, now, wanted):
    assert languages.asked_for(text, now) == wanted


def test_the_rules_understand_it_too():
    patch = parse("jazz in hindi", StationState()).patch
    assert (patch.genre, patch.language) == ("jazz", "Hindi")
    back = parse("english lyrics please", HINDI)
    assert back.patch.language == "" and not back.notes and back.understood


def test_it_goes_back():
    state, changes = apply_patch(HINDI, StatePatch(language="english"))
    assert state.language == "" and changes == ["sung in: Hindi \u2192 English"]
    assert apply_patch(StationState(), StatePatch(add_lyric_style=["in Hindi"]))[0].language == "Hindi"  # wherever it was put


def test_it_stays_with_the_genre_it_was_asked_for():
    rap = StationState(genre="chill rap", language="Hindi")
    assert apply_patch(rap, StatePatch(blend={"trap": .6, "chill rap": .4}))[0].language == "Hindi"
    assert apply_patch(rap, StatePatch(blend={"trap": .5, "jazz": .5}))[0].language == ""
    assert apply_patch(HINDI, StatePatch(genre="jazz", language="Hindi"))[0].language == "Hindi"


def test_wishes_about_the_writing_can_be_taken_back():
    state = StationState(lyric_style=("intricate internal rhymes", "complex flow"))
    assert apply_patch(state, StatePatch(remove_lyric_style=["complex flow"]))[0].lyric_style == ("intricate internal rhymes",)
    assert apply_patch(state, StatePatch(remove_lyric_style=["all"]))[0].lyric_style == ()


def test_stations_from_before():
    state = StationState(**json.loads(json.dumps({"genre": "trap", "lyric_style": ["hindi", "complex flow"]})))
    assert (state.language, state.lyric_style) == ("Hindi", ("complex flow",))


async def test_the_writer_is_told_and_not_to_resort_to_cliches():
    async def asked(state, avoid=(), seed=1):
        seen = []
        await gemini({"title": "X", "lyrics": GOOD, "names_real_people": False}, seen=seen).write_lyrics(state, 75, seed, avoid)
        return json.loads(seen[0].content)
    body = await asked(HINDI, ["Bina Shor", "Bina Awaaz", "Bina Mausam", "Slow Week"])
    assert "in Hindi, in Latin letters" in body["system_instruction"] and "stereotype" in body["system_instruction"] and "left" not in body["input"].split("bina")[0][-5:]
    assert "leave them out altogether: bina." in body["input"] and "market at closing time" not in " ".join([(await asked(HINDI, seed=n))["input"] for n in range(40)])
    assert "stereotype" not in (await asked(StationState()))["system_instruction"]
    with pytest.raises(ProviderError):
        await gemini(500).write_lyrics(HINDI, 75, 1)


async def test_the_ai_fills_it_in():
    r = await gemini({"language": "English", "reply": said("English it is.")}).interpret("back to english", HINDI, Context())
    assert r.patch.language == ""


def test_a_saved_song_in_the_wrong_language_is_the_last_resort():
    library = Library()
    one = next(x for x in library.fallbacks if x.vocals and not x.comedy)
    other = one.model_copy(update={"file": "hindi.mp3", "title": "Hindi", "station": {"lyric_style": ["hindi"]}})
    assert isinstance(other, SavedTrack) and other.language == "Hindi" and one.language == ""
    library.fallbacks = [other, one]
    state = StationState(genre=one.genre, bpm=one.bpm)
    assert library.pick_fallback(state, rng=random.Random(1)) is one and library.pick_fallback(state.model_copy(update={"language": "Hindi"}), rng=random.Random(1)) is other


async def test_the_station_does_it_even_when_the_ai_forgets(make):
    s = await make(state=HINDI.model_copy(update={"genre": "trap"}))

    async def forgets(text, state, context):
        from app.models import Interpretation, Line
        return Interpretation(patch=StatePatch(), replies=[Line(host="Rakim", text="English lyrics only. Got it.")], source="gemini")
    s.providers.language.interpret = forgets
    reply = await s.say("i want english lyrics not HINDI")
    assert s.state.language == "" and reply["changes"] == ["sung in: Hindi \u2192 English"] and reply["arrives"]
