"""The station on a clock that runs 20 times faster, with instant fake songs."""

import asyncio
import time
import uuid

import numpy as np
import pytest
import soundfile as sf

from app import station as station_module
from app.analysis import SongAnalysis
from app.audio import RATE
from app import config
from app.config import Providers
from app.models import GeneratedSong, Interpretation, Line, Speech, StatePatch, StationState, StationType
from app.providers.base import NotReady, ProviderError, RateLimited
from app.providers.mock_language import MockLanguage
from app.providers.mock_speech import MockSpeech
from app.station import Clock, Station, sound_of, vary

SPEED = 20


class FakeMusic:
    """Takes `takes_s` of station time per song. Never runs two jobs at once, or it complains."""
    name = "fake"

    def __init__(self, takes_s=20, fail=lambda n: None):
        self.takes_s, self.fail, self.requests, self.busy = takes_s, fail, [], False

    async def generate(self, request, folder):
        assert not self.busy, "two songs at once on one GPU"
        self.busy = True
        self.requests.append(request)
        n = len(self.requests)
        try:
            await asyncio.sleep(self.takes_s / SPEED)
            if error := self.fail(n):
                raise error
            path = folder / f"song{n}.flac"
            path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(path, np.zeros((RATE // 10, 2)), RATE)
            return GeneratedSong(path=path, seconds=request.seconds, provider="fake")
        finally:
            self.busy = False


class QuickTalker:
    """The mock voice takes a while to babble, which is 20 times longer on this clock."""
    name = "instant"

    async def speak(self, text, folder, host=None, urgent=True):
        path = folder / f"{uuid.uuid4().hex}.wav"
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(path, np.zeros(100), 24000)
        return Speech(path=path, seconds=0.35 * len(text.split()), text=text)


def fake_finish(song, state, asked, words, made_in):
    end, bar = song.seconds, 240 / asked.bpm
    a = SongAnalysis(seconds=end, start=0, end=end, loudness_lufs=-18, gain=1, bpm=asked.bpm, bpm_confidence=0.9, key=asked.key,
                     bars=[i * bar for i in range(int(end / bar))], key_confidence=0.6, vocal_confidence=0.9, looping=0,
                     vocals=[(8, end / 2 - 3), (end / 2 + 3, end - 8)] if asked.has_vocals else [])
    return station_module.Track(id=song.path.stem, title=words.title, path=song.path, analysis=a, state=state, played_as=asked, lyrics=words.text)


def fake_join(folder, seconds):
    path = folder / f"join_{uuid.uuid4().hex}.flac"
    sf.write(path, np.zeros((RATE // 10, 2)), RATE)
    return station_module.Join(path.stem, path, seconds)


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(station_module, "finish", fake_finish)
    monkeypatch.setattr(station_module, "render_blend", lambda old, new, change, folder: fake_join(folder, change.seconds))
    monkeypatch.setattr(station_module, "render_bed", lambda old, change, seconds, folder: fake_join(folder, seconds))
    monkeypatch.setattr(config, "BUFFER", 2)
    monkeypatch.setattr(config, "PAUSED_BUFFER", 4)
    made = []

    async def build(music=None, language=None, speech=None, **kw):
        s = Station(Providers(music or FakeMusic(), language or MockLanguage(), speech or QuickTalker()), folder=tmp_path, clock=Clock(SPEED), seed=1, **kw)
        s.events = s.subscribe()
        s.events._maxsize = 0  # nobody reads it until the end
        await s.start()
        made.append(s)
        return s

    yield build
    for s in made:
        for t in s._tasks:
            t.cancel()


async def until(check, station_seconds=200):
    end = time.monotonic() + station_seconds / SPEED
    while time.monotonic() < end:
        if check():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("it never happened")


def events(s, kind):
    return [e for e in list(s.events._queue) if e["kind"] == kind]


async def test_starts_at_once_and_fills_the_buffer(make):
    s = await make(second_versions=False)
    assert s.now.track.source == "saved"
    await until(lambda: len(s.queue) == 2)
    await asyncio.sleep(0.3)
    assert len(s.queue) == 2 and len(s.providers.music.requests) == 2


async def test_plays_on_without_dead_air(make):
    s = await make(second_versions=False)
    await until(lambda: s.metrics.songs_played >= 5, 600)
    assert s.metrics.dead_air_s == 0 and s.metrics.saved_played == 1
    changes = events(s, "next")
    assert len(changes) >= 4 and any(e["voices"] for e in changes) and any(e["glide"] is None for e in changes)


async def test_blends_when_asked_to(make, tmp_path):
    s = await make(second_versions=False)
    assert s.transition == "crossfade"
    s.set_transition("blend")
    await until(lambda: s.metrics.songs_played >= 4, 600)
    assert s.metrics.dead_air_s == 0
    blends = [e["glide"]["seconds"] for e in events(s, "next")[1:] if not e["voices"]]  # the first change was planned before the switch
    assert blends and all(10 < x < 22 for x in blends)
    assert Station(s.providers, folder=tmp_path).transition == "blend"  # remembered


async def test_correction_drops_old_songs_and_is_heard_in_the_next_one(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    old = {t.id for t in s.queue}
    reply = await s.say("switch to metal")
    assert reply["changes"] and reply["lines"] and s.queue == [] and s.metrics.discarded == 2
    await until(lambda: s.now.track.state.genre == "metal" and s.now.track.source == "new")
    assert s.now.track.id not in old
    assert s.providers.music.requests[2].seconds <= 75  # a short first song, to arrive sooner
    c = s.corrections[0]
    assert c.ack_s < 0.5 and 20 <= c.audible_s < 75
    assert s.metrics.dead_air_s == 0


async def test_corrections_close_together_make_one_song(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    for text in ("switch to metal", "faster", "no guitar"):
        await s.say(text)
    await until(lambda: s.queue)
    first = s.providers.music.requests[2].state
    assert first.genre == "metal" and first.bpm > 138 and "guitar" in first.exclusions


async def test_a_song_in_the_making_is_thrown_away_if_the_station_changed(make):
    s = await make(second_versions=False)
    await until(lambda: s.providers.music.busy)
    await s.say("switch to jazz")
    await until(lambda: s.queue)
    assert s.queue[0].state.genre == "jazz" and s.shelf[0].state.genre == "pop"


async def test_undo_brings_the_old_songs_back(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    ids, before = [t.id for t in s.queue], s.state
    await s.say("switch to metal")
    await s.say("undo")
    assert sound_of(s.state) == sound_of(before) and [t.id for t in s.queue] == ids
    assert s.state.revision > before.revision
    assert "nothing to undo" in (await s.say("undo"))["lines"][0]["text"]


async def test_a_topic_does_not_cut_the_current_song_short(make):
    s = await make(second_versions=False)
    await until(lambda: s.now.track.source == "new")
    await s.say("sing about my cat")
    assert not s.leave_now and s.queue == []
    await until(lambda: s.queue)
    assert "my cat" in s.providers.music.requests[-1].lyrics.text.lower()


async def test_more_like_this_and_keep_vibe_stop_the_wandering(make):
    s = await make(second_versions=False)
    await until(lambda: s.now.track.source == "new")
    liked = s.now.track.played_as
    n = len(s.providers.music.requests)
    await s.say("more like this")
    assert not s.leave_now
    await until(lambda: len(s.queue) == 2)
    assert all((r.state.bpm, r.state.key) == (liked.bpm, liked.key) for r in s.providers.music.requests[n + 1:])
    await s.say("keep this vibe")
    assert s._hold == float("inf")


async def test_a_song_that_just_started_gets_a_fair_go(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    s.next()
    began = s.now.began
    await s.say("switch to metal")
    await until(lambda: s.coming, 300)
    assert s.coming["at"] - began >= station_module.MIN_PLAY_S - 0.5


# ---- the listener at the controls ----

async def test_next_is_immediate_and_previous_goes_back(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    first, (second, third) = s.now.track, s.queue
    cue = s.now.cue
    s.next()
    assert s.now.track is second and s.queue == [third] and s.now.cue != cue and s.snapshot()["now"]["fade_s"] > 0.5
    s.previous()  # it has only just begun
    assert s.now.track is first and s.queue[0] is second and first not in s.played
    s.seek(first.id, 20)
    s.previous()  # further in: from the top
    assert s.now.track is first and s.now.in_at == first.analysis.start
    s.next()
    assert s.now.track is second
    assert (await s.say("skip"))["lines"] and s.now.track is third
    assert (await s.say("previous song"))["lines"] and s.now.track is second
    await until(lambda: s.metrics.songs_played >= 7, 600)
    assert s.metrics.dead_air_s == 0


async def test_seeking_forwards_and_back(make):
    s = await make(second_versions=False)
    await until(lambda: s.now.track.source == "new")
    song = s.now.track
    assert s.seek(song.id, 30) and 29.9 < s.now.position(s.air()) < 31
    assert not s.seek("another", 5)
    s.pause()
    assert s.paused and s.seek(song.id, 12) and s.paused and s.now.position(s.air()) == 12
    s.resume()
    s.seek(song.id, 9999)
    await until(lambda: s.now.track is not song, 30)
    assert s.metrics.dead_air_s < 0.5


async def test_seeking_back_keeps_the_song_that_was_promised_next(make):
    s = await make(second_versions=False)
    await until(lambda: s.queue and s.coming and s.coming["track"].source == "new", 400)
    promised = s.coming["track"]
    s.seek(s.now.track.id, 5)
    assert s.coming is None and s.queue[0] is promised
    await until(lambda: s.now.track is promised, 200)


async def test_next_during_a_talk_segment_starts_the_song(make):
    s = await make(second_versions=False)
    await until(lambda: s.now.glide and s.now.glide.voices and s.now.began - s.air() > 2, 900)
    song = s.now.track
    s.next()
    assert s.now.track is song and s.now.began - s.air() < 1


@pytest.mark.parametrize("fail", [lambda n: ProviderError("out of memory"), lambda n: NotReady("loading"), lambda n: RuntimeError("a bug")])
async def test_music_never_stops_when_every_song_fails(make, fail):
    s = await make(FakeMusic(1, fail))
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert s.metrics.dead_air_s == 0 and s.metrics.saved_played == s.metrics.songs_played
    titles = [e["track"]["title"] for e in events(s, "next")]
    assert len(set(titles)) >= 3 and s.library.pick_fallback(s.state).title not in titles  # not the song it opened with


async def test_recovers_after_failures(make):
    s = await make(FakeMusic(5, lambda n: ProviderError("hiccup") if n < 3 else None), second_versions=False)
    await until(lambda: len(s.queue) == 2)
    assert s.metrics.failures == 2


async def test_language_failure_falls_back_to_the_rules(make):
    class Limited(MockLanguage):
        async def interpret(self, *a):
            raise RateLimited("quota")

        async def write_lyrics(self, *a):
            raise RateLimited("quota")

        async def talk(self, *a):
            raise RateLimited("quota")

    s = await make(language=Limited(), second_versions=False)
    assert (await s.say("switch to funk"))["changes"]
    await until(lambda: s.queue)
    assert s.queue[0].state.genre == "funk" and s.queue[0].lyrics


async def test_second_versions_only_when_the_buffer_is_full_and_ratings_count(make):
    s = await make(FakeMusic(5))
    await until(lambda: s.queue and s.queue[0].other)
    assert len(s.queue) == 2 and s.providers.music.requests[2].lyrics == s.providers.music.requests[0].lyrics
    first, second = s.queue[0], s.queue[0].other
    assert s.rate(first.id, "b") and s.queue[0] is second and events(s, "rating")
    assert not s.rate("gone", "a")


async def test_a_correction_wins_over_a_second_version(make):
    s = await make(FakeMusic(20))
    await until(lambda: len(s.providers.music.requests) == 3)
    await s.say("switch to metal")
    await until(lambda: s.queue)
    assert s.providers.music.requests[3].state.genre == "metal" and s.queue[0].state.genre == "metal"


async def test_old_files_are_deleted(make, monkeypatch):
    monkeypatch.setattr(station_module.time, "time", lambda: 9e12)  # everything looks old
    s = await make(FakeMusic(3), second_versions=False)
    await until(lambda: s.metrics.songs_played >= 7, 1000)
    assert len(list(s.songs_folder.glob("*.flac"))) <= 2 + station_module.KEEP_PLAYED + 2
    assert all(t.path.exists() for t in s.tracks().values())


def test_variation_stays_blendable():
    import random

    from app.transitions import MAX_KEY_DISTANCE, key_distance
    rng = random.Random(0)
    for key in ("C major", "F# minor", "Bb minor", "Eb major"):
        s = StationState(key=key, bpm=120, station_type=StationType.vocal)
        for _ in range(20):
            v = vary(s, rng)
            assert 117 <= v.bpm <= 123 and key_distance(s.key, v.key) <= MAX_KEY_DISTANCE


# ---- pausing, the line-up and saved songs ----

async def test_pause_stops_time_but_not_the_band(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    reply = await s.say("hold on a second")
    assert s.paused and reply["lines"]
    position = s.now.position(s.air())
    await until(lambda: len(s.queue) == 4)  # gets further ahead
    assert s.now.position(s.air()) == position and s.snapshot()["paused"]
    began = s.snapshot()["now"]["began"]
    s.resume()
    assert s.now.position(s.air()) - position < 2 and s.snapshot()["now"]["began"] >= began
    await until(lambda: s.metrics.songs_played >= 3, 400)
    assert s.metrics.dead_air_s == 0


async def test_rests_when_nobody_is_listening(make, monkeypatch):
    monkeypatch.setattr(station_module, "AWAY_S", 5)
    s = await make(second_versions=False)
    s.unsubscribe(s.events)
    await until(lambda: s.paused)
    await until(lambda: len(s.queue) == 2)
    made = len(s.providers.music.requests)
    await asyncio.sleep(1)
    assert len(s.providers.music.requests) == made
    s.subscribe()
    assert not s.paused
    s.pause()  # a pause the listener asked for is not undone by opening another page
    s.subscribe()
    assert s.paused


async def test_a_waiting_song_can_be_removed_and_is_replaced(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    unwanted, other = s.queue
    assert s.remove(unwanted.id) and s.queue == [other] and not s.remove(unwanted.id)
    await until(lambda: len(s.queue) == 2)
    assert unwanted not in s.queue


async def test_saved_songs_can_be_asked_for_by_name(make, tmp_path):
    s = await make(second_versions=False)
    await until(lambda: s.now.track.source == "new")
    title = s.now.track.title
    assert "Saved" in (await s.say("save this song"))["lines"][0]["text"] and s.now.track.kept == title
    again = Station(Providers(FakeMusic(), MockLanguage(), MockSpeech()), folder=tmp_path, clock=Clock(SPEED))
    assert title in again.song_titles()  # still there next time


async def test_play_leftovers(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    waiting = list(s.queue)
    reply = await s.say("play leftovers")
    assert "Who Ate My Leftovers" in reply["lines"][0]["text"] and s.now.track.title == "Who Ate My Leftovers" and s.queue == waiting
    await s.say("switch to metal")
    await until(lambda: s.now.track.state.genre == "metal", 200)
    assert s.metrics.dead_air_s == 0
    assert "don't have" in s.request("Bohemian Something Else")[0]


async def test_a_request_plays_now_and_keeps_the_song_that_was_next(make):
    s = await make(second_versions=False)
    await until(lambda: s.coming and s.coming["track"].source == "new", 400)
    promised = s.coming["track"]
    s.request("leftovers")
    assert s.now.track.title == "Who Ate My Leftovers" and s.queue[0] is promised


async def test_a_requested_song_does_not_come_straight_back(make):
    s = await make(FakeMusic(1, lambda n: ProviderError("out of memory")))
    s.request("last exit open")
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert [e["track"]["title"] for e in events(s, "next")].count("Last Exit Open") == 0


# ---- the RJ ----

async def test_replies_are_spoken_and_stop_when_interrupted(make):
    s = await make(second_versions=False)
    await until(lambda: s.hello)
    await s.say("switch to metal")
    await until(lambda: events(s, "voice"))
    voice = events(s, "voice")[0]
    assert s.audio_file(voice["id"]).exists() and voice["host"] == "Rakim"
    await s.say("faster")
    assert events(s, "hush") and s.voice_s


async def test_talk_segments_every_two_or_three_songs_fit_over_the_music(make):
    s = await make(second_versions=False)
    s.set_hosts(["rakim", "luna"])
    await until(lambda: s.metrics.songs_played >= 9, 1500)
    talks = [bool(e["voices"]) for e in events(s, "next")]
    gaps = [b - a for a, b in zip([i for i, t in enumerate(talks) if t], [i for i, t in enumerate(talks) if t][1:])]
    assert gaps and set(gaps) <= {2, 3} and s.metrics.dead_air_s == 0
    for e in events(s, "next"):
        if e["voices"]:
            first, last = e["voices"][0], e["voices"][-1]
            assert first["after"] > 0.5 and last["after"] + last["seconds"] < e["glide"]["seconds"]
            assert {v["host"] for v in e["voices"]} == {"Rakim", "Luna"}


async def test_a_quick_sound_comes_before_the_answer(make, tmp_path):
    class Quick(MockSpeech):
        def quick(self, host, rng):
            path = tmp_path / "mm.wav"
            sf.write(path, np.zeros(100), 24000)
            return Speech(path=path, seconds=0.1, text="")

    s = await make(speech=Quick(), second_versions=False)
    await s.say("switch to metal")
    await until(lambda: len(events(s, "voice")) >= 2)
    first = events(s, "voice")[0]
    assert first["quick"] and s.audio_file(first["id"]).exists()


async def test_the_ai_can_change_the_station_and_answer_in_one_go(make):
    class Clever(MockLanguage):
        async def interpret(self, text, state, context):
            assert context.playing and context.hosts[0][0] == "Luna"
            patch = StatePatch(genre="jazz", add_topics=["a lost umbrella", "humiliating my boss"])
            return Interpretation(patch=patch, replies=[Line(host="Luna", text="Jazz it is!")], source="gemini")

    s = await make(language=Clever(), second_versions=False)
    s.set_hosts(["luna"])
    reply = await s.say("something with a hat on")
    assert reply["lines"] == [{"host": "Luna", "text": "Jazz it is!"}] and s.state.genre == "jazz"
    assert s.state.topics == ("a lost umbrella",)  # the safety check applies to the AI as well
    assert any("Jazz it is!" in x for x in s.context().talk)


async def test_the_radio_goes_on_without_a_voice(make):
    class Mute(MockSpeech):
        async def speak(self, *a):
            raise ProviderError("no voice")

    s = await make(speech=Mute(), second_versions=False)
    assert (await s.say("switch to funk"))["lines"]
    await until(lambda: s.metrics.songs_played >= 3, 500)
    assert s.metrics.dead_air_s == 0


async def test_a_failed_join_becomes_a_crossfade(make, monkeypatch):
    s = await make(second_versions=False)
    s.set_transition("blend")

    def broken(*a):
        raise RuntimeError("no join")
    monkeypatch.setattr(station_module, "render_blend", broken)
    monkeypatch.setattr(station_module, "render_bed", broken)
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert s.metrics.dead_air_s == 0 and all(e["glide"] is None and e["change"]["bars"] == 0 for e in events(s, "next"))
