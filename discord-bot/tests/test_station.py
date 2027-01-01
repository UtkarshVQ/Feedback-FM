"""Against a small station of our own, which can also misbehave."""
import asyncio
import io
import json
import time

import numpy as np
import pytest
import soundfile as sf
from aiohttp import web

from bot import station as module
from bot.sound import RATE, Mixer
from bot.station import NotThere, Station


def mp3(seconds=20):
    f, t = io.BytesIO(), np.arange(round(seconds * RATE)) / RATE
    sf.write(f, .3 * np.sin(2 * np.pi * 440 * t), RATE, format="MP3", subtype="MPEG_LAYER_III")
    return f.getvalue()


SOUND = mp3()


def track(id_, **more):
    return {"id": id_, "title": id_.title(), "url": "http://127.0.0.1:1/elsewhere", "genre": "jazz", "blend": [], "seconds": 20, "gain": 1, "bpm": 100.4, "key": "C major", "lines": [], "lyrics": "[verse]\nLa la", **more}


def snapshot(id_="one", began=None, cue=1, **more):
    now = time.time()
    return {"kind": "snapshot", "time": now, "paused": False, "rj": "on", "hosts": ["Luna"], "listeners": 1, "together": False,
            "now": {"track": track(id_), "began": now if began is None else began, "in_at": 0, "cue": cue, "fade_s": .1, "join": None}, "next": None, "soon": None, **more}


class Fake:
    def __init__(self):
        self.first, self.sent, self.fetched, self.ws, self.sound = snapshot(), [], [], [], SOUND
        self.app = web.Application()
        self.app.add_routes([web.get("/ws", self.talk), web.get("/audio/{id}", self.audio), web.get("/away", lambda r: web.Response(text="secret"))])

    async def talk(self, request):
        assert request.headers["Origin"] == f"http://{request.host}"
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.ws.append(ws)
        if self.first:
            await ws.send_json(self.first)
        async for m in ws:
            self.sent.append(json.loads(m.data))
            if "ask" in self.sent[-1]:
                await ws.send_json({"kind": "ask", "state": "waiting", "words": "jazz"})
            if "say" in self.sent[-1]:
                await ws.send_json({"kind": "ask", "state": "said", "lines": [{"host": "Luna", "text": "English again."}, "odd", {"host": "Luna"}], "changes": ["sung in: Hindi \u2192 English", 5], "notes": None, "arrives": {"in_s": 60, "after_this": True}})
        return ws

    async def audio(self, request):
        self.fetched.append(request.match_info["id"])
        return web.Response(body=self.sound)

    async def say(self, *messages):
        for m in messages:
            await (self.ws[-1].send_str(m) if isinstance(m, str) else self.ws[-1].send_json(m))
        await asyncio.sleep(.25)


@pytest.fixture
async def fake():
    f = Fake()
    runner = web.AppRunner(f.app, shutdown_timeout=.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    f.address = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    yield f
    await runner.cleanup()


@pytest.fixture
async def station(fake):
    s = Station(fake.address, Mixer(1.))
    yield s
    await s.close()


async def until(check, seconds=5):
    for _ in range(int(seconds / .02)):
        if check():
            return
        await asyncio.sleep(.02)
    raise AssertionError("it never happened")


async def test_tunes_in_part_way(fake, station):
    fake.first = snapshot(began=time.time() - 5)
    await station.open()
    await until(lambda: station.mixer.heard("one"))
    assert station.mixer.heard("one") == pytest.approx(time.time() - fake.first["now"]["began"], abs=.4)
    assert (station.song.title, station.song.bpm, station.hosts) == ("One", 100, ["Luna"])
    assert fake.fetched == ["one"]  # from the station itself, whatever address it gave


async def test_the_next_song_comes_exactly_when_agreed(fake, station):
    await station.open()
    await until(lambda: station.mixer.heard("one") is not None)
    began = fake.first["now"]["began"]
    await fake.say(snapshot(began=began, next={"change": {"out_at": 3, "in_at": 1, "fade_s": .5}, "at": began + 3, "track": track("two"), "join": None, "voices": []}))
    old, new = station.mixer.voices["one"], station.mixer.voices["two"]
    assert new.start == old.start + 3 * RATE - old.offset and new.offset == RATE and old.ends == new.start + RATE // 2


async def test_a_skip_replaces_everything(fake, station):
    await station.open()
    await until(lambda: station.mixer.heard("one") is not None)
    changed = []
    station.on_change = lambda: changed.append(station.song.id)
    await fake.say(snapshot("two", cue=2))
    await until(lambda: station.mixer.heard("two") is not None)
    assert list(station.mixer.voices) == ["two"] and changed == ["two"]


async def test_catches_up_when_it_fell_behind(fake, station):
    await station.open()
    await until(lambda: station.mixer.heard("one") is not None)
    await fake.say(snapshot(began=fake.first["now"]["began"] - 8))
    await until(lambda: (station.mixer.heard("one") or 0) > 7)


async def test_a_request_and_what_became_of_it(fake, station):
    await station.open()
    news = []
    station.on_news = news.append
    assert (await station.ask("jazz " * 60))["state"] == "waiting" and len(fake.sent[0]["ask"]) <= 140
    await fake.say({"kind": "ask", "state": "coming", "words": "jazz"})
    assert news == [{"state": "coming", "words": "jazz", "seconds": 0}]
    assert not await station.skip() and len(fake.sent) == 1  # only when listening together


async def test_nonsense_changes_nothing(fake, station):
    await station.open()
    bad = snapshot("two")
    await fake.say("not json", "[]", "7", "[" * 5000, {"kind": "snapshot"}, {"kind": "speech", "id": "x", "sound": "!!!"}, {"kind": "voice", "id": "../../etc"}, {"kind": "what"},
                   {**bad, "now": {**bad["now"], "began": "soon"}}, {**bad, "now": {**bad["now"], "track": track("../secret")}}, {**bad, "now": {**bad["now"], "track": {**track("two"), "gain": None}}},
                   {**bad, "time": True}, '{"kind": "snapshot", "time": NaN}')
    assert station.song.id == "one" and len(fake.ws) == 1 and all(i in ("one",) for i in fake.fetched)


async def test_sounds_that_are_too_big_or_not_sounds(fake, station, monkeypatch):
    fake.sound = b"<html>" * 100
    await station.open()
    await asyncio.sleep(.2)
    assert station.mixer.heard("one") is None and not station.mixer.voices
    monkeypatch.setattr(module, "MOST_BYTES", 1000)
    fake.sound = SOUND
    await fake.say(snapshot())
    assert station.mixer.heard("one") is None
    monkeypatch.undo()
    await fake.say(snapshot())  # and it tries again
    await until(lambda: station.mixer.heard("one") is not None)


async def test_a_station_cant_send_the_bot_elsewhere(fake, station):
    async def away(request):
        raise web.HTTPFound("/away")
    fake.audio_was = fake.audio
    await station.open()
    await until(lambda: station.mixer.heard("one") is not None)
    app = web.Application()
    app.add_routes([web.get("/audio/{id}", away), web.get("/away", lambda r: web.Response(body=SOUND))])
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    station.address = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    with pytest.raises(module.aiohttp.ClientError):
        await station._fetch("two", 60)
    await runner.cleanup()


async def test_comes_back_after_a_lost_connection(fake, station, monkeypatch):
    monkeypatch.setattr(module.random, "uniform", lambda a, b: .1)
    await station.open()
    await fake.ws[0].close()
    await until(lambda: len(fake.ws) == 2)


async def test_off_the_air_for_good(fake, station, monkeypatch):
    monkeypatch.setattr(module.random, "uniform", lambda a, b: .05)
    monkeypatch.setattr(module, "PATIENCE_S", .3)
    await station.open()
    why = []
    station.on_gone = why.append
    fake.first = None
    await fake.ws[0].close()
    for _ in range(20):
        await asyncio.sleep(.1)
        if why:
            break
        await fake.ws[-1].close()
    assert why == ["The station went off the air."]


async def test_a_full_house_and_nobody_there(fake, station):
    fake.first = {"kind": "full"}
    with pytest.raises(NotThere, match="full house"):
        await station.open()


async def test_the_hosts_controls(fake):
    s = Station(fake.address, Mixer(), "the-secret-code-123")
    fake.first = snapshot("one", remote={"liked": None})
    await s.open()
    try:
        await until(lambda: fake.sent)
        assert fake.sent[0] == {"code": "the-secret-code-123"} and s.remote and s.liked is None
        assert not s.talks  # an older radio
        await fake.say(snapshot("one", remote={"liked": None, "talk": True}))
        await until(lambda: s.talks)
        assert await s.say("english please", "Ann") == {"state": "said", "words": "", "seconds": 0, "lines": [("Luna", "English again.")], "changes": ["sung in: Hindi \u2192 English"], "notes": [], "when": "from the next song"}
        assert fake.sent.pop() == {"say": "english please", "by": "Ann"}
        assert await s.control("like")
        await until(lambda: len(fake.sent) == 2)
        assert fake.sent[1] == {"control": "like", "song": "one"}
        changed = []
        s.on_change = lambda: changed.append(s.liked)
        await fake.say(snapshot("one", remote={"liked": True}))
        await until(lambda: changed == [True])
        await fake.say(snapshot("one"))  # the code is no longer good
        await until(lambda: not s.remote)
        assert not await s.control("next") and len(fake.sent) == 2
    finally:
        await s.close()
