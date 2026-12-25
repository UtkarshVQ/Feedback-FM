"""The station on a clock that runs 20 times faster, with instant fake songs."""

import asyncio
import time

import numpy as np
import pytest
import soundfile as sf

from app import station as station_module
from app.analysis import SongAnalysis
from app.audio import RATE
from app.config import Providers
from app.models import GeneratedSong, StationState, StationType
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


def fake_finish(song, state, asked, words, made_in):
    end, bar = song.seconds, 240 / asked.bpm
    a = SongAnalysis(seconds=end, start=0, end=end, loudness_lufs=-18, gain=1, bpm=asked.bpm, bpm_confidence=0.9, key=asked.key,
                     bars=[i * bar for i in range(int(end / bar))], key_confidence=0.6, vocal_confidence=0.9, looping=0,
                     vocals=[(8, end / 2 - 3), (end / 2 + 3, end - 8)] if asked.has_vocals else [])
    return station_module.Track(id=song.path.stem, title=words.title, path=song.path, analysis=a, state=state, played_as=asked, lyrics=words.text)


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(station_module, "finish", fake_finish)
    made = []

    async def build(music=None, language=None, **kw):
        s = Station(Providers(music or FakeMusic(), language or MockLanguage(), MockSpeech()), folder=tmp_path, clock=Clock(SPEED), seed=1, **kw)
        s.events = s.subscribe()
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
    await asyncio.sleep(1)
    assert len(s.queue) == 2 and len(s.providers.music.requests) == 2


async def test_plays_on_without_dead_air(make):
    s = await make(second_versions=False)
    await until(lambda: s.metrics.songs_played >= 5, 600)
    assert s.metrics.dead_air_s == 0 and s.metrics.saved_played == 1
    changes = events(s, "next")
    assert all(0 < e["change"]["enter_after"] < e["change"]["fade_s"] or e["change"]["kind"] == "blend" for e in changes)


async def test_correction_drops_old_songs_and_is_heard_in_the_next_one(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    old = {t.id for t in s.queue}
    reply = await s.say("switch to metal")
    assert reply["changes"] and reply["rj"] and s.queue == [] and s.metrics.discarded == 2
    await until(lambda: s.now.track.state.genre == "metal" and s.now.track.source == "new")
    assert s.now.track.id not in old
    assert s.providers.music.requests[2].seconds <= 75  # a short first song, to arrive sooner
    c = s.corrections[0]
    assert c.ack_s < 0.5 and 20 <= c.audible_s < 60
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
    assert "nothing to undo" in (await s.say("undo"))["rj"]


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
    song = s.now.track.id
    await until(lambda: s.now.track.id != song)
    began = s.now.began
    await s.say("skip")
    await until(lambda: s.coming)
    assert s.coming["at"] - began >= station_module.MIN_PLAY_S - 0.5


async def test_skip_leaves_early(make):
    s = await make(second_versions=False)
    await until(lambda: len(s.queue) == 2)
    playing, at = s.now.track.id, s.clock.now()
    await s.say("skip")
    await until(lambda: s.now.track.id != playing)
    assert s.clock.now() - at < 30


@pytest.mark.parametrize("fail", [lambda n: ProviderError("out of memory"), lambda n: NotReady("loading"), lambda n: RuntimeError("a bug")])
async def test_music_never_stops_when_every_song_fails(make, fail):
    s = await make(FakeMusic(1, fail))
    await until(lambda: s.metrics.songs_played >= 4, 700)
    assert s.metrics.dead_air_s == 0 and s.metrics.saved_played == s.metrics.songs_played
    assert len({e["track"]["title"] for e in events(s, "next")}) >= 3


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

        async def dj_line(self, *a):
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
