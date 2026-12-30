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
from app.models import GeneratedSong, Interpretation, Line, Lyrics, Speech, StatePatch, StationState, StationType
from app.providers.base import NotReady, ProviderError, RateLimited
from app.providers.mock_language import MockLanguage
from app.providers.mock_speech import MockSpeech
from app.taste import Taste
from app.station import EVERYTHING, Clock, Station, sound_of, vary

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
    monkeypatch.setattr(station_module, "render_bed", lambda old, change, seconds, folder: fake_join(folder, seconds))
    monkeypatch.setattr(config, "BUFFER", 2)
    monkeypatch.setattr(config, "PAUSED_BUFFER", 4)
    made = []

    async def build(music=None, language=None, speech=None, live=None, **kw):
        s = Station(Providers(music or FakeMusic(), language or MockLanguage(), speech or QuickTalker(), live), folder=tmp_path, clock=Clock(SPEED), seed=1, **kw)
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
    assert len(changes) >= 4 and any(e["voices"] for e in changes) and any(e["join"] is None for e in changes)


async def test_correction_drops_old_songs_and_is_heard_in_the_next_one(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    old = {t.id for t in s.queue}
    reply = await s.say("switch to metal")
    assert reply["changes"] and reply["lines"] and s.queue == [] and s.metrics.discarded == 2
    await until(lambda: s.now.track.state.genre == "metal" and s.now.track.source == "new")
    assert s.now.track.id not in old
    assert s.corrections[0].ack_s < 0.5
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


async def test_a_change_never_cuts_a_song_short_but_says_when_it_is_ready(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    s.next()
    song = s.now.track
    assert s.snapshot()["ready"] is None
    await s.say("switch to metal")
    await until(lambda: s.snapshot()["ready"])
    ready = s.snapshot()["ready"]
    assert s.now.track is song and events(s, "ready")[0]["title"] == ready["title"]
    await until(lambda: s.coming, 300)
    assert s.coming["track"].id == ready["id"] and s.coming["at"] >= s.now.when(song.analysis.end - 20)
    s.request(ready["title"])  # or at once, if they press the button
    assert s.now.track.id == ready["id"] and s.snapshot()["ready"] is None


async def test_songs_can_be_lined_up_in_order(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    made = list(s.queue)
    one, two = [x.title for x in s.library.fallbacks if x.vocals and x.title != s.now.track.title][:2]
    assert s.queue_up(one) and s.queue_up(two)
    assert [t.title for t in s.queue[:2]] == [one, two] and s.queue[2:] == made
    assert s.queue_up(s.now.track.title) is None
    await s.say("switch to metal")  # new songs change, the ones they picked stay
    assert [t.title for t in s.queue] == [one, two]
    s.next()
    assert s.now.track.title == one


async def test_a_song_whose_singer_ran_out_of_words_is_made_again(make, monkeypatch):
    monkeypatch.setattr(station_module, "lost_words", lambda lines, n=iter([True]): next(n, False))
    s = await make(second_versions=False)
    await until(lambda: s.queue)
    first, again = s.providers.music.requests[:2]
    assert again.lyrics == first.lyrics and again.seed != first.seed and again.seconds < first.seconds
    assert s.metrics.rejected == 1 and events(s, "rejected")[0]["why"] == station_module.OUT_OF_WORDS


async def test_a_talk_waits_for_the_live_voice_instead_of_another_one(make):
    live = FakeLive(lambda host, said: [])
    s = await make(live=live, second_versions=False)
    await until(lambda: s.queue)
    live.ready, old, new = False, s.now.track, s.queue[0]
    change = station_module.plan_talk(old.analysis, new.analysis)
    for _ in range(station_module.PUT_OFF):
        assert await s._make_join(old, new, change, "break") is None
    assert (await s._make_join(old, new, change, "break")).voices  # it can't stay away for ever


async def test_two_takes_are_for_calibration_only(make, tmp_path):
    s = await make()
    assert not s.second_versions and not s.snapshot()["two_takes"]
    s.set_two_takes(True)
    assert Station(s.providers, folder=tmp_path).second_versions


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
    await until(lambda: s.now.join and s.now.began - s.air() > 2, 900)
    song = s.now.track
    s.next()
    assert s.now.track is song and s.now.began - s.air() < 1


@pytest.mark.parametrize("fail", [lambda n: ProviderError("out of memory"), lambda n: NotReady("loading"), lambda n: RuntimeError("a bug")])
async def test_music_never_stops_when_every_song_fails(make, fail):
    s = await make(FakeMusic(1, fail))
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert s.metrics.dead_air_s == 0 and s.metrics.saved_played == s.metrics.songs_played
    titles = [e["track"]["title"] for e in events(s, "next")]
    assert len(set(titles)) == len(titles) >= 3  # none of them twice


async def test_recovers_after_failures(make):
    s = await make(FakeMusic(5, lambda n: ProviderError("hiccup") if n < 3 else None), second_versions=False)
    await until(lambda: len(s.queue) == 2)
    assert s.metrics.failures == 2


async def test_language_failure_falls_back_to_the_rules(make):
    class Limited(MockLanguage):
        async def interpret(self, *a):
            raise RateLimited("quota")

        async def write_lyrics(self, *a, **kw):
            raise RateLimited("quota")

        async def talk(self, *a):
            raise RateLimited("quota")

    s = await make(language=Limited(), second_versions=False)
    assert (await s.say("switch to funk"))["changes"]
    await until(lambda: s.queue)
    assert s.queue[0].state.genre == "funk" and s.queue[0].lyrics


async def test_second_versions_only_when_the_buffer_is_full_and_ratings_count(make):
    s = await make(FakeMusic(5), second_versions=True)
    await until(lambda: s.queue and s.queue[0].other)
    assert len(s.queue) == 2 and s.providers.music.requests[2].lyrics == s.providers.music.requests[0].lyrics
    first, second = s.queue[0], s.queue[0].other
    assert s.rate(first.id, "b") and s.queue[0] is second and events(s, "rating")
    assert not s.rate("gone", "a")


async def test_a_correction_wins_over_a_second_version(make):
    s = await make(FakeMusic(20), second_versions=True)
    await until(lambda: len(s.providers.music.requests) == 3)
    await s.say("switch to metal")
    await until(lambda: s.queue)
    assert s.providers.music.requests[3].state.genre == "metal" and s.queue[0].state.genre == "metal"


async def test_old_files_are_deleted(make, monkeypatch):
    monkeypatch.setattr(station_module, "UNFINISHED_S", 2)
    s = await make(FakeMusic(3), second_versions=False)
    await until(lambda: s.metrics.songs_played >= 7, 1000)
    assert len(list(s.songs_folder.glob("*.flac"))) <= 2 + station_module.KEEP_PLAYED + 2
    assert all(t.path.exists() for t in s.tracks().values())


def test_variation_is_small():
    import random

    from app.transitions import key_distance
    rng = random.Random(0)
    for key in ("C major", "F# minor", "Bb minor", "Eb major"):
        s = StationState(key=key, bpm=120, station_type=StationType.vocal)
        for _ in range(20):
            v = vary(s, rng)
            assert 115 <= v.bpm <= 125 and key_distance(s.key, v.key) <= 2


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
            assert first["after"] > 0.5 and last["after"] + last["seconds"] < e["join"]["seconds"]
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


async def test_a_failed_talk_segment_becomes_a_crossfade(make, monkeypatch):
    s = await make(second_versions=False)
    s.set_crossfade(7)

    def broken(*a):
        raise RuntimeError("no join")
    monkeypatch.setattr(station_module, "render_bed", broken)
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert s.metrics.dead_air_s == 0 and all(e["join"] is None for e in events(s, "next"))
    assert {e["change"]["fade_s"] for e in events(s, "next")[1:]} == {7}


async def test_the_crossfade_can_be_turned_off_and_is_remembered(make, tmp_path):
    s = await make(second_versions=False)
    s.set_crossfade(0)
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert s.metrics.dead_air_s < 0.5 and min(e["change"]["fade_s"] for e in events(s, "next")) < 0.05
    assert Station(s.providers, folder=tmp_path).crossfade_s == 0


# ---- keeping promises about when a change is heard ----

async def test_a_correction_calls_off_the_old_style_song_that_was_next(make):
    s = await make(second_versions=False)
    await until(lambda: s.coming and s.coming["track"].source == "new" and s.now.track.source == "new" and s.coming["at"] - s.air() > 2.5, 600)
    promised, song, position = s.coming["track"], s.now.track, s.now.position(s.air())
    await s.say("switch to metal")
    assert s.coming is None and promised not in s.queue and s.now.track is song
    assert 0 <= s.now.position(s.air() + 0.4) - position < 3  # carries on from where it was
    await until(lambda: s.now.track is not song, 200)
    assert s.now.track is not promised and s.metrics.dead_air_s == 0


async def test_says_when_another_song_has_to_come_first(make):
    s = await make(FakeMusic(20), second_versions=False)
    await until(lambda: len(s.queue) == 2 and s.now.track.source == "new")
    s.metrics.making_s = [20.0]
    song = s.now.track
    s.seek(song.id, 5)
    reply = await s.say("switch to metal")
    assert not reply["arrives"]["another_first"] and reply["arrives"]["in_s"] == pytest.approx(s.now.when(song.analysis.end) - s.air(), abs=3)
    s.seek(song.id, song.analysis.end - 12)
    reply = await s.say("switch to jazz")
    assert reply["arrives"]["another_first"] and any(reply["lines"][-1]["text"].endswith(x) for x in station_module.MEANWHILE)
    await until(lambda: s.now.track.source == "saved", 60)  # the song till then
    await until(lambda: s.now.track.state.genre == "jazz" and s.now.track.source == "new", 400)
    assert s.metrics.dead_air_s == 0


async def test_the_song_that_was_asked_for_is_introduced(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    await s.say("switch to metal")
    await until(lambda: s.coming and s.coming["track"].state.genre == "metal" and s.coming["track"].source == "new", 300)
    said = [v["text"] for v in s.coming["join"].voices]
    assert len(said) == 1
    await until(lambda: s.metrics.songs_played >= 5, 600)
    songs = [e for e in events(s, "next") if e["voices"] and e["track"]["genre"] == "metal"]
    assert songs[0]["voices"][0]["text"] == said[0] and s._awaited is None


async def test_the_pages_controls_change_the_station_without_a_word(make):
    s = await make(second_versions=False)
    out = s.tune(StatePatch(genre="jazz", clean_mode=True, add_topics=["a lost umbrella"]))
    assert s.state.genre == "jazz" and s.state.clean_mode and out["arrives"]["in_s"] > 0 and not events(s, "voice")
    s.tune(StatePatch(remove_topics=["a lost umbrella"]))
    assert s.state.topics == ()
    assert s.tune(StatePatch(genre="jazz")) == {"changes": [], "notes": [], "arrives": None}


# ---- the live voice ----

class FakeTalk:
    def __init__(self, live, host):
        self.live, self.host, self.closed = live, host, False

    async def send(self, said):
        self.said = said
        self.live.said.append((self.host.name, said))

    async def events(self, do=None):
        script = self.live.script(self.host.name, self.said)
        if isinstance(self.said, bytes):
            yield "listener", "make it jazz"
        for kind, what in script:
            if isinstance(what, Exception):
                raise what
            if kind == "do":
                self.live.results.append(do(*what))
            else:
                yield kind, what
            await asyncio.sleep(0)

    async def close(self):
        self.closed = True


class FakeLive:
    name = "fake live"
    ready = True

    def __init__(self, script):
        self.script, self.said, self.results, self.opened = script, [], [], []

    async def answering(self, host, others, state, context):
        self.opened.append(FakeTalk(self, host))
        return self.opened[-1]

    async def aside(self, host, others, state, context):
        return await self.answering(host, others, state, context)

    async def perform(self, event, hosts, state, details, rng, context):
        return [station_module.Clip(hosts[0].name, f"live {event}", np.zeros(24000, np.float32))]


JAZZ = [("do", ("radio", {"genre": "jazz"})), ("words", "Jazz, "), ("sound", b"\0" * 9600), ("words", "then."), ("sound", b"\0" * 9600)]


@pytest.mark.parametrize("said", ["make it jazz", b"\1" * 32000])
async def test_the_live_voice_answers_and_changes_the_station(make, said):
    live = FakeLive(lambda host, said: JAZZ)
    s = await make(live=live, second_versions=False)
    await until(lambda: s.hello)
    assert s.hello[0]["text"] == "live welcome"
    s.listen()
    reply = await s.converse(said)
    assert s.state.genre == "jazz" and reply["text"] == "make it jazz" and reply["lines"] == [{"host": "Rakim", "text": "Jazz, then."}]
    assert "genre: pop → jazz" in live.results[0] and "another song till then" in live.results[0] or "next song" in live.results[0]
    assert len(live.opened) == 1  # the line opened when the button went down was used
    order = [e["kind"] for e in s.events._queue if e["kind"] in ("listener", "understood", "speech", "speech_end", "heard")]
    assert order == ["listener", "understood", "speech", "speech", "speech_end", "heard"] or order == ["understood", "listener", "speech", "speech", "speech_end", "heard"]
    await until(lambda: s.coming and s.coming["track"].state.genre == "jazz", 300)
    assert s.coming["join"].voices[0]["text"] == "live arrival"


async def test_the_live_voice_is_told_when_nothing_changed(make):
    live = FakeLive(lambda host, said: [("do", ("radio", {"genre": "pop"})), ("words", "It is pop."), ("sound", b"\0" * 9600)])
    s = await make(live=live, second_versions=False)
    await s.say("play pop")
    assert "Nothing changed" in live.results[0] and s.state.revision == 0


@pytest.mark.parametrize("script", [[("x", ProviderError("hung up"))], [("x", RateLimited("quota"))]])
async def test_without_the_live_voice_the_old_way_answers(make, script):
    s = await make(live=FakeLive(lambda host, said: script), second_versions=False)
    reply = await s.say("switch to metal")
    assert s.state.genre == "metal" and reply["understood_by"] == "rules" and reply["lines"]
    assert await s.converse(b"\1" * 32000) is None  # spoken: the web server turns it into text first


async def test_a_change_made_before_the_live_voice_fails_is_still_acknowledged(make):
    s = await make(live=FakeLive(lambda host, said: [*JAZZ[:1], ("x", ProviderError("hung up"))]), second_versions=False)
    reply = await s.say("make it jazz")
    assert s.state.genre == "jazz" and s.state.revision == 1 and reply["lines"]


async def test_talking_over_the_live_voice_silences_it_but_keeps_the_change(make):
    s = None

    def script(host, said):
        yield JAZZ[0]
        s.hush()
        yield from JAZZ[1:]
    s = await make(live=FakeLive(script), second_versions=False)
    await s.say("make it jazz")
    assert s.state.genre == "jazz" and not events(s, "speech")


async def test_two_live_hosts(make, monkeypatch):
    monkeypatch.setattr(station_module, "CHIME_IN", 1)
    live = FakeLive(lambda host, said: [("words", f"{host} here."), ("sound", b"\0" * 9600)])
    s = await make(live=live, second_versions=False)
    s.set_hosts(["rakim", "luna"])
    reply = await s.say("Luna, how was your day?")
    assert [x["host"] for x in reply["lines"]] == ["Luna", "Rakim"] and "Luna here." in live.said[-1][1]
    live.script = lambda host, said: [("do", ("hand_over", {}))] if host == "Rakim" else [("words", "Me?"), ("sound", b"\0" * 9600)]
    monkeypatch.setattr(station_module, "CHIME_IN", -1)
    for _ in range(4):
        assert [x["host"] for x in (await s.converse(b"\1" * 32000))["lines"]] == ["Luna"]


async def test_bringing_on_the_other_live_host(make):
    live = FakeLive(lambda host, said: [("do", ("radio", {"action": "host", "target": "luna"})), ("words", "Fine."), ("sound", b"\0" * 9600)] if host == "Rakim"
                    else [("words", "Hello!"), ("sound", b"\0" * 9600)])
    s = await make(live=live, second_versions=False)
    reply = await s.say("get your colleague")
    assert [x["host"] for x in reply["lines"]] == ["Rakim", "Luna"] and [h.name for h in s.rjs] == ["Luna"]


async def test_a_line_nobody_uses_is_closed(make, monkeypatch):
    monkeypatch.setattr(station_module, "WARM_S", 0.05)
    live = FakeLive(lambda host, said: JAZZ)
    s = await make(live=live, second_versions=False)
    s.listen()
    await asyncio.sleep(0.15)
    assert live.opened[0].closed and not s._warm


async def test_the_chosen_voice_is_remembered(make, tmp_path):
    s = await make(second_versions=False)
    assert s.set_voice("rakim", accent="irish") and s.rjs[0].live == "en-ie-csagent-1" and not s.set_voice("rakim", "full")
    assert s.set_voice("rakim", "easy") and Station(s.providers, folder=tmp_path).rjs[0].live == "en-ie-podcaster-2"


# ---- the listener's own stations, and doing without the RJ ----

MINE = StationState(name="Porch", genre="country", bpm=92, key="G major", moods=("warm",), instruments=("banjo", "harmonica", "drums"), lead="banjo", singer="woman", topics=("my cat",))


async def test_a_designed_station_is_played_saved_and_found_again(make, tmp_path):
    s = await make(second_versions=False)
    result = s.design(MINE, save=True)
    assert "station: Porch" in result["changes"] and "in front: banjo" in result["changes"] and result["arrives"]
    assert s.state.lead == "banjo" and len(s.history) == 1
    await until(lambda: s.now.track.source == "new" and s.now.track.state.name == "Porch")
    await s.say("faster")
    assert s.state.name == "Porch" and s.state != MINE and s.stations.get("porch").bpm == 92
    await s.say("switch to jazz")
    assert (s.state.name, s.state.lead, s.state.singer) == ("", "", "any")
    await s.say("play my station porch")
    assert s.state.bpm == 92 and s.state.name == "Porch"
    await s.say("undo")
    assert s.state.genre == "jazz"
    again = Station(s.providers, folder=tmp_path)
    assert again.stations.get("PORCH").instruments == MINE.instruments
    assert s.tune_to("nope") is None and s.delete_station("Porch") and not s.delete_station("Porch")


async def test_designs_go_through_the_same_checks(make):
    s = await make(second_versions=False)
    bad = MINE.model_copy(update={"topics": ("make fun of my boss Dave", "rain"), "sound": "like daft punk, warm", "exclusions": ("drums", "banjo"), "name": "x" * 90})
    notes = s.design(bad)["notes"]
    assert notes and s.state.topics == ("rain",) and "daft" not in s.state.sound.lower() and s.state.exclusions == ("banjo",)
    assert s.state.lead == "" and "banjo" not in s.state.instruments and "drums" in s.state.instruments and len(s.state.name) == 40


async def test_without_the_rj_nobody_talks_but_everything_works(make):
    live = FakeLive(lambda host, said: JAZZ)
    s = await make(live=live, second_versions=False)
    s.set_rj("off")
    seen, opened = len(s.events._queue), len(live.opened)
    s.listen()
    reply = await s.say("switch to metal")
    assert reply["changes"] and reply["lines"] == [] and s.state.genre == "metal"
    assert (await s.say("make fun of my boss Dave"))["notes"] and (await s.say("lovely weather"))["notes"]
    s._until_talk = 0
    await until(lambda: s.metrics.songs_played >= 4, 700)
    kinds = list(s.events._queue)[seen:]
    assert not [e for e in kinds if e["kind"] in ("voice", "speech")] and not [e for e in kinds if e["kind"] == "next" and e["join"]]
    assert len(live.opened) == opened and s.snapshot()["hello"] == [] and s.metrics.dead_air_s == 0


async def test_a_muted_rj_answers_in_writing(make, tmp_path):
    s = await make(second_versions=False)
    await s.say("mute the rj")
    assert s.rj == "muted" and Station(s.providers, folder=tmp_path).rj == "muted"
    before = len(events(s, "voice"))
    assert (await s.say("switch to metal"))["lines"]
    await asyncio.sleep(0.2)
    assert len(events(s, "voice")) == before
    await s.say("bring back the rj")
    assert s.rj == "on"


async def test_switching_the_rj_off_ends_a_talk_segment(make):
    s = await make(second_versions=False)
    s._until_talk = 1
    await until(lambda: s.coming and s.coming["join"] and s.coming["at"] - s.air() > 2)  # with less, it is too late to change
    promised = s.coming["track"]
    s.set_rj("off")
    assert s.coming is None and promised in s.queue
    s.set_rj("on")
    s._until_talk = 1
    await until(lambda: s.now.join and s.now.began - s.air() > 3)
    s.set_rj("off")
    assert s.now.join is None and s.now.began - s.air() < 1
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert s.metrics.dead_air_s < 0.5


# ---- what the listener likes ----

async def test_it_opens_with_a_different_song_every_time(tmp_path):
    from app.station import EVERYTHING
    first = []
    for seed in range(7):
        s = Station(Providers(FakeMusic(), MockLanguage(), QuickTalker(), None), folder=tmp_path, seed=seed, state=EVERYTHING)
        first.append(s._opening())
    titles = [t.title for t in first]
    assert all(a != b for a, b in zip(titles, titles[1:])) and len(set(titles)) >= 5
    assert all(t.analysis.vocals and t.title != "Who Ate My Leftovers" for t in first)  # comedy is its own station


async def test_a_dislike_moves_on_and_is_remembered(make, tmp_path):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    song = s.now.track
    assert s.like(song.id, False) and s.now.track is not song
    assert Taste(tmp_path / "taste.json").said(song.saved_as) is False
    assert not s.like("nothing", True)
    s.next()
    now = s.now.track
    assert s.like(now.id, True) and s.now.track is now and now.public()["liked"] is True
    s.like(now.id, None)
    assert len(s.taste.ratings) == 1
    s.forget_taste()
    assert not s.taste.ratings and song.liked is None


async def test_the_for_you_station_plays_different_genres(make):
    from app.station import EVERYTHING
    s = await make(state=EVERYTHING, second_versions=False)
    await until(lambda: s.metrics.songs_made >= 4, 1500)
    genres = [r.state.genre for r in s.providers.music.requests]
    assert len(set(genres[:3])) == 3 and "for you" not in genres
    reply = await s.say("a bit slower")
    assert s.state.genre == "for you" and reply["changes"]


async def test_every_song_is_arranged_differently_until_asked_to_stay(make):
    s = await make(second_versions=False)
    await until(lambda: s.metrics.songs_made >= 5, 1500)
    bands = [r.arrangement.described() for r in s.providers.music.requests]
    assert len(set(bands)) >= 4
    await until(lambda: s.now.track.arrangement, 600)
    s._do("keep_vibe", None)
    same, made = s.now.track.arrangement, len(s.providers.music.requests)
    s.next()
    await until(lambda: len(s.providers.music.requests) >= made + 2, 800)
    assert s.providers.music.requests[-1].arrangement == same


async def test_a_promise_the_live_voice_forgot_is_kept(make):
    class Late(MockLanguage):
        async def interpret(self, text, *a):
            assert "already answered" in text
            return Interpretation(patch=StatePatch(add_moods=["sad"]))

    s = await make(language=Late(), second_versions=False)
    a = station_module.Answer("x", "I just got dumped", [Line(host="Rakim", text="I\u2019ll put something more appropriate on.")])
    await s._keep_promise(a, s.clock.now())
    assert "sad" in s.state.moods and a.arrives
    b = station_module.Answer("y", "meh", [Line(host="Rakim", text="Say the word and we can try something else.")])
    await s._keep_promise(b, s.clock.now())
    assert not b.changes


async def test_an_even_mix_takes_turns(make):
    from app.state import apply_patch
    even = {"metal": 0.5, "disco": 0.5}
    s = await make(state=apply_patch(StationState(), StatePatch(blend=even))[0], second_versions=False)
    await until(lambda: s.metrics.songs_made >= 2, 1500)
    assert {r.state.genre for r in s.providers.music.requests[:2]} == {"metal", "disco"}
    assert s.state.genre == "metal" and dict(s.state.blend) == even


def sung_by(s):
    return [r.lyrics.text for r in s.providers.music.requests if r.lyrics]


async def test_no_two_songs_share_their_words(make, tmp_path):
    s = await make(FakeMusic(1), second_versions=False, state=EVERYTHING)
    for genre in ("funk", "metal", "jazz", "techno", "country", "soul", "trap", "disco"):
        n = len(s.providers.music.requests)
        await s.say(f"switch to {genre}")
        await until(lambda: len(s.providers.music.requests) >= n + 2)
    words = sung_by(s)
    assert 8 <= len(set(words)) == len(words)
    assert any(not r.lyrics and not r.state.has_vocals for r in s.providers.music.requests)  # with no Gemini and no words left, the band plays alone


async def test_a_repeating_songwriter_is_sent_back_and_then_replaced(make):
    class Stuck(MockLanguage):
        name = "gemini"

        async def write_lyrics(self, state, seconds, seed, avoid=(), **kw):
            return await MockLanguage.write_lyrics(self, state, seconds, 1)  # the same song every time

    s = await make(FakeMusic(1), Stuck(), second_versions=False)
    await until(lambda: len(s.providers.music.requests) >= 2)
    words = sung_by(s)
    assert len(set(words)) == len(words) and any("again" in e["text"] for e in events(s, "problem"))


async def test_spare_words_are_written_ahead_and_used_when_the_songwriter_is_out(make):
    class Sometimes(MockLanguage):
        name, out, n = "gemini", False, 0

        async def write_lyrics(self, *a, **kw):
            if self.out:
                raise RateLimited("quota")
            self.n += 1
            return Lyrics(title=f"Song {self.n}", text="[Verse 1]\n" + "\n".join(f"line {i} of song number {self.n}" for i in range(8)) + "\n\n[Chorus]\nla")

    writer = Sometimes()
    s = await make(FakeMusic(1), writer, second_versions=False)
    await until(lambda: s.book.spares)
    writer.out, spare = True, s.book.spares[0]["text"]
    await s.say("switch to funk")
    await until(lambda: any(r.lyrics and r.lyrics.text == spare for r in s.providers.music.requests))


async def test_words_wait_for_the_music_model(make):
    asked = []

    class Counting(MockLanguage):
        async def write_lyrics(self, *a, **kw):
            asked.append(1)
            return await MockLanguage.write_lyrics(self, *a, **kw)

    s = await make(FakeMusic(1, lambda n: NotReady("loading") if n < 4 else None), Counting(), second_versions=False)
    await until(lambda: s.metrics.songs_made >= 1)
    assert len(asked) <= 2


class Says(MockLanguage):
    """Understands every message the same way."""
    def __init__(self, **meaning):
        super().__init__()
        self.meaning = meaning

    async def interpret(self, text, state, context):
        return Interpretation(**{"patch": StatePatch(), "source": "gemini", **self.meaning})


@pytest.mark.parametrize("language", [
    MockLanguage(),
    Says(like_song="Teeth of the Storm", replies=[Line(host="Rakim", text="Loud it is.")]),
    Says(action="more_like_this", replies=[Line(host="Rakim", text="More of it.")]),  # what went wrong: that's about the song that's on
])
async def test_songs_like_a_named_song_are_like_that_song(make, language):
    s = await make(second_versions=False, language=language, state=StationState(genre="lo-fi hip hop", bpm=78, station_type=StationType.instrumental, topics=("rain",)))
    s.request("Slow Elevator")
    playing, before = s.now.track, s.state
    reply = await s.say("play music that is similar to Teeth of the Storm")
    that = next(x for x in s.library.everything if x.title == "Teeth of the Storm")
    assert (s.state.genre, s.state.bpm, s.state.key) == (that.genre, that.bpm, that.key) and s.state.has_vocals and s.state.topics == ("rain",)
    assert reply["changes"][0] == "sounds like: Teeth of the Storm"
    assert s.now.track is playing and playing.liked is None and not s.taste.ratings
    n = len(s.providers.music.requests)
    await until(lambda: len(s.providers.music.requests) > n + 1)
    assert s.providers.music.requests[-1].state.genre == that.genre
    s._do("undo", None)
    assert sound_of(s.state) == sound_of(before)


async def test_a_song_to_play_and_go_by(make):
    s = await make(second_versions=False)
    s.request("Slow Elevator")
    await s.say("why are you playing me jazz, play songs like Teeth of the Storm. Matter of fact play Teeth of the Storm while you look")
    assert s.now.track.title == "Teeth of the Storm" and s.state.genre == s.now.track.played_as.genre != "jazz"


async def test_the_rj_owns_up_when_nothing_changed(make):
    s = await make(second_versions=False, language=Says(replies=[Line(host="Rakim", text="I'll tighten it up right away.")]))
    reply = await s.say("go for it")
    assert not reply["changes"] and "didn't catch" in reply["lines"][0]["text"]


async def test_kept_songs_remember_how_they_were_made(make):
    s = await make(second_versions=False, state=StationState(genre="trap", bpm=144, sound="cold bells", singer="woman"))
    await until(lambda: s.queue)
    made = s.queue[0]
    made.arrangement = station_module.arrange(made.played_as, s.taste, s.rng)
    s.next()
    title = s.save(s.now.track.id)
    again = s._as_track(next(x for x in s.library.everything if x.title == title))
    assert again.played_as.sound == "cold bells" and again.played_as.singer == "woman" and again.arrangement == s.now.track.arrangement


async def test_the_queue_is_the_listeners_to_arrange(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    made = [t.id for t in s.queue]
    one, two, three = [x.title for x in s.library.fallbacks if x.title != s.now.track.title][:3]
    s.queue_up(one), s.queue_up(two), s.queue_up(three, first=True, by=("x", "Asha"))
    assert [t.title for t in s.queue[:3]] == [three, one, two] and s.queue[0].public()["by"] == "Asha"
    ids = [t.id for t in s.queue]
    s.reorder([ids[2], "gone", ids[3], ids[0]])
    assert [t.id for t in s.queue] == [ids[2], ids[3], ids[0], ids[1], ids[4]]  # those left out keep their order, at the end
    s.queue_up(two, first=True)  # again: it moves, it isn't there twice
    assert [t.title for t in s.queue].count(two) == 1
    assert s.clear_queue() == 3 and [t.id for t in s.queue] == made
    assert s.alike(one)["changes"] and s.alike("nope") is None
