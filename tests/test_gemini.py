"""Gemini with a stand-in for Google's server: no key and no internet needed."""

import json

import httpx
import pytest

from app import config
from app.models import Context, StationState, StationType
from app.providers.base import ProviderError, RateLimited
from app.providers.gemini import WRITERS, Gemini, tidy_lyrics

GOOD = "[Verse 1]\n" + "\n".join(["The van was double parked", "You carried out the lamp", "Your mother held the door", "And counted every box"]) \
    + "\n\n[Chorus]\n" + "\n".join(["Leave the kettle", "Leave the kettle on", "I'll be ten more minutes", "Then I'm gone"]) + "\n\n[Outro]\nLeave the kettle on"


def gemini(*answers, seen=None):
    left = list(answers)

    async def reply(request):
        if seen is not None:
            seen.append(request)
        answer = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(answer, int):
            return httpx.Response(answer, json={"error": {"message": "no"}})
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return httpx.Response(200, json={"steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": text}]}],
                                         "usage": {"total_input_tokens": 10, "total_output_tokens": 5}})
    return Gemini("secret-key", httpx.MockTransport(reply))


def said(text="Fine."):
    return [{"host": "Rakim", "text": text}]


async def test_a_message_becomes_changes_and_a_reply_in_one_call():
    seen = []
    g = gemini({"genre": "dnb", "tempo_factor": 0.9, "add_instruments": ["talkbox"], "add_moods": ["chill"], "action": "none", "reply": said("Bold.")}, seen=seen)
    r = await g.interpret("dnb but sleepy", StationState(), Context(playing="Slow Week", talk=["Listener: hi"]))
    assert (r.patch.genre, r.patch.tempo_factor, r.patch.add_instruments, r.patch.add_moods) == ("drum and bass", 0.9, ["vocoder"], ["relaxed"])
    assert r.action is None and r.replies[0].text == "Bold." and r.source == "gemini" and len(seen) == 1
    body = json.loads(seen[0].content)
    assert "Slow Week" in body["input"] and "Listener: hi" in body["input"] and body["store"] is False
    assert seen[0].headers["x-goog-api-key"] == "secret-key" and "secret-key" not in str(seen[0].url)


async def test_bad_values_are_dropped_and_good_ones_kept():
    g = gemini({"genre": "jazz", "tempo_factor": 9, "key": "H major", "bpm": 0, "action": "play", "target": "Leftovers",
                "reply": [{"host": "Nobody", "text": "Sure (laughs) 🎷"}]})
    r = await g.interpret("x", StationState(), Context())
    assert r.patch.genre == "jazz" and r.patch.tempo_factor is None and r.patch.key is None and r.patch.bpm is None
    assert (r.action, r.target) == ("play", "Leftovers") and (r.replies[0].host, r.replies[0].text) == ("Rakim", "Sure")


async def test_artist_names_never_reach_the_songs():
    r = await gemini({"genre": "daft punk", "sound": "like Daft Punk, filtered loops", "reply": said()}).interpret("x", StationState(), Context())
    assert r.patch.genre == "french house" and "daft" not in r.patch.sound.lower() and "filtered loops" in r.patch.sound


async def test_rate_limits_give_it_a_rest():
    seen = []
    g = gemini(429, seen=seen)
    for _ in range(3):
        with pytest.raises(RateLimited):
            await g.interpret("x", StationState(), Context())
    assert len(seen) == 2  # both models once, and then it doesn't keep knocking


async def test_the_other_model_takes_over_when_the_main_one_is_used_up():
    seen = []
    g = gemini(429, {"reply": said()}, seen=seen)
    for _ in range(2):
        assert (await g.interpret("x", StationState(), Context())).replies
    assert [json.loads(r.content)["model"] == g.model for r in seen] == [True, False, False]


async def test_good_writers_take_over_from_each_other_and_the_quick_one_comes_last():
    asked, answers = [], {WRITERS[0]: 429, WRITERS[1]: 503}

    def server(request):
        asked.append(json.loads(request.content)["model"])
        if code := answers.get(asked[-1]):
            return httpx.Response(code, json={"error": {"message": "limit: 20 requests per day"}})
        text = json.dumps({"plan": "x", "title": "Leave the Kettle On", "lyrics": GOOD, "names_real_people": False})
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]})

    g = Gemini("key", httpx.MockTransport(server))
    for _ in range(2):
        assert (await g.write_lyrics(StationState(), 75, 1)).title == "Leave the Kettle On"
    assert asked == [*WRITERS, WRITERS[2]]  # the two that can't aren't bothered again
    answers[WRITERS[2]] = 500
    await g.write_lyrics(StationState(), 75, 1)
    assert asked[-2:] == [WRITERS[2], g.model]


@pytest.mark.parametrize("state, rapped", [({"genre": "conscious rap"}, True), ({"genre": "chill rap"}, True), ({"genre": "boom bap"}, True), ({"genre": "soul"}, False), ({"genre": "trapeze swing"}, False)])
async def test_every_song_is_asked_to_rhyme_well(state, rapped):
    seen = []
    await gemini({"title": "X", "lyrics": GOOD, "names_real_people": False}, seen=seen).write_lyrics(StationState(**state), 75, 1)
    body = json.loads(seen[0].content)
    assert "more than the last syllable" in body["system_instruction"] and ("It is rapped" in body["system_instruction"]) is rapped and ("two in three of its rhymes" in body["input"]) is not rapped


@pytest.mark.parametrize("answer", [500, 403, "not json", "[]"])
async def test_every_failure_is_a_provider_error_without_the_key(answer):
    with pytest.raises(ProviderError) as e:
        await gemini(answer).interpret("x", StationState(), Context())
    assert "secret-key" not in str(e.value)


async def test_lyrics_are_checked_and_get_one_more_try():
    seen = []
    cheesy = GOOD.replace("Your mother held the door", "Neon shadows, whispers, echoes, embers")
    song = await gemini({"title": "Kettle", "lyrics": cheesy, "names_real_people": False},
                        {"title": "Leave the Kettle On", "lyrics": GOOD, "names_real_people": False}, seen=seen).write_lyrics(StationState(), 75, 1)
    assert song.title == "Leave the Kettle On" and len(seen) == 2 and "neon" in json.loads(seen[1].content)["input"]
    for bad in ({"lyrics": GOOD, "names_real_people": True}, {"lyrics": "[Verse]\nla", "names_real_people": False},
                {"lyrics": GOOD.replace("You carried", "Taylor Swift carried"), "names_real_people": False}):
        with pytest.raises(ProviderError, match="not good enough"):
            await gemini({"title": "X", **bad}).write_lyrics(StationState(), 75, 1)


async def test_the_songwriter_hears_the_listeners_wishes():
    seen = []
    state = StationState(genre="chill rap", topics=("parking",), lyric_style=("intricate rhymes",), clean_mode=True, station_type=StationType.unhinged)
    await gemini({"title": "X", "lyrics": GOOD, "names_real_people": False}, seen=seen).write_lyrics(state, 75, 1, ["Old Song"])
    body = json.loads(seen[0].content)
    assert all(x in body["input"] for x in ("parking", "intricate rhymes", "Keep it clean", "Old Song")) and "comedy station" in body["system_instruction"]


async def test_two_hosts():
    cast = Context(hosts=[("Rakim", "dry", "a man"), ("Luna", "lively", "a woman")])
    seen = []
    lines = await gemini({"reply": [{"host": "luna", "text": "Hi!"}, {"host": "Rakim", "text": "No."}]}, seen=seen).talk("change", StationState(), ["next: X"], 1, cast)
    assert [x.host for x in lines] == ["Luna", "Rakim"] and "Both are on air" in json.loads(seen[0].content)["system_instruction"]


def test_lyrics_are_tidied():
    assert tidy_lyrics("**[Verse 1]** Hello\r\n\r\n\r\nthere [Chorus]\nyes") == "[Verse 1]\nHello\nthere\n\n[Chorus]\nyes"


def test_settings_file(tmp_path, monkeypatch):
    import os
    monkeypatch.setattr(os, "environ", {"RJ": "luna"})
    (tmp_path / ".env").write_text("# comment\nGEMINI_API_KEY = abc \nRJ=both\n#LANGUAGE_PROVIDER=rules\nEMPTY=\n", encoding="utf-8")
    config.load_env(tmp_path / ".env")
    config.best_available()
    assert os.environ["GEMINI_API_KEY"] == "abc" and os.environ["RJ"] == "luna" and os.environ["LANGUAGE_PROVIDER"] == "gemini" and "EMPTY" not in os.environ
    os.environ.clear()
    config.best_available()
    assert os.environ["LANGUAGE_PROVIDER"] == "rules"


async def test_an_overloaded_model_is_covered_by_its_sister():
    asked = []

    def server(request):
        model = json.loads(request.content)["model"]
        asked.append(model)
        if len(asked) == 1:
            return httpx.Response(503)
        text = json.dumps({"reply": [{"host": "Rakim", "text": "So I moved a chair. [sigh] It took all day, and honestly, it looked better before I did it. This is X."}]})
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]})

    lines = await Gemini("key", httpx.MockTransport(server)).talk("break", StationState(), ["next: X (pop)"], 1, Context())
    assert len(set(asked)) == 2 and "[sigh]" in lines[0].text


def test_a_wish_that_was_listed_but_not_filled_in_still_counts():
    from app.providers.gemini import from_wishes, read_meaning
    out = {"wishes": ["lead: banjo", "remove_topics: trucks", "add_topics: my cat", "tempo_factor: 0.93", "clean_mode: true", "station_type: unhinged", "nonsense", "reply: hi"],
           "lead": "banjo", "add_topics": ["my cat"]}
    patch = read_meaning(from_wishes(out)).patch
    assert (patch.lead, patch.remove_topics, patch.add_topics, patch.tempo_factor, patch.clean_mode, patch.station_type) == ("banjo", ["trucks"], ["my cat"], 0.93, True, "unhinged")
    assert read_meaning(from_wishes({"wishes": ["bpm: very slow"], "genre": "jazz"})).patch.genre == "jazz"


async def test_an_unreadable_song_is_asked_for_once_more():
    song = {"title": "Kettle On", "lyrics": GOOD, "names_real_people": False}
    assert (await gemini("{oops", song).write_lyrics(StationState(), 75, 1)).title == "Kettle On"
    with pytest.raises(ProviderError):
        await gemini("{oops").write_lyrics(StationState(), 75, 1)


def test_a_song_to_go_by():
    from app.providers.gemini import read_meaning
    meaning = read_meaning({"like_song": " Dead Battery ", "genre": "", "action": "none"})
    assert meaning.like_song == "Dead Battery" and meaning.understood and meaning.action is None
    assert read_meaning({"genre": "jazz"}).like_song is None


async def test_a_slow_model_gets_help_from_its_sister():
    import asyncio
    import time
    asked = []

    async def server(request):
        model = json.loads(request.content)["model"]
        asked.append(model)
        if len(asked) == 1:
            await asyncio.sleep(30)
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": json.dumps({"ok": model})}]}]})

    g, began = Gemini("key", httpx.MockTransport(server)), time.monotonic()
    answer = await g._ask("", "", {}, 10, 1.0)
    assert answer == {"ok": asked[1]} and asked[0] != asked[1] and time.monotonic() - began < 1
