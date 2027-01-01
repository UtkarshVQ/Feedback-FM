"""Listens along with a station, exactly like the page behind the link does, and tells the mixer what to play when."""

import asyncio
import base64
import json
import math
import random
import re
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import aiohttp
import numpy as np

from .sound import JOIN_S, LONGEST_LINE_S, RATE, Doubler, Line, Mixer, decode

MOST_BYTES, MOST_MESSAGE = 60_000_000, 2_000_000
ID = re.compile(r"[\w.-]{1,120}")
AGREE_S = 1.5      # further than this from the station, and the music moves to where it should be
PATIENCE_S = 180   # for a station that went quiet
ANSWER_S, REPLY_S = 20, 60  # the RJ thinks first, and may have somebody else to answer
LATER = ("coming", "playing", "no", "name")  # what became of a request, some time after it was sent


class NotThere(Exception):
    """Why there's nothing to hear, in words for the people in the channel."""


def text(raw: object, most: int = 200) -> str:
    return " ".join(raw.split())[:most] if isinstance(raw, str) else ""


def number(raw: object, least: float, most: float) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        raise ValueError("not a number")
    return min(most, max(least, float(raw)))


def reply(m: dict) -> dict:
    """What the RJ said, what changed, and when it will be heard."""
    lines = [(text(x.get("host"), 30), text(x.get("text"), 500)) for x in (m.get("lines") or [])[:4] if isinstance(x, dict)]
    arrives = m["arrives"] if isinstance(m.get("arrives"), dict) else {}
    return {"lines": [x for x in lines if x[1]], "changes": [c for x in (m.get("changes") or [])[:8] if (c := text(x, 150))], "notes": [c for x in (m.get("notes") or [])[:4] if (c := text(x, 200))],
            "when": "" if not arrives else "from the next song" if arrives.get("after_this") is True else f"in about {round(number(arrives.get('in_s') or 0, 0, 3600))}s"}


def name(raw: object) -> str:
    if not isinstance(raw, str) or not ID.fullmatch(raw) or set(raw) == {"."}:
        raise ValueError("not a name")
    return raw


@dataclass
class Song:
    id: str
    title: str
    genre: str
    seconds: float
    gain: float
    bpm: int
    key: str
    lyrics: str

    @classmethod
    def read(cls, d: dict) -> "Song":
        genres = [g for g in (text(x, 40) for x in d.get("blend") or [] if isinstance(x, str)) if g][:3] or [text(d.get("genre"), 40)]
        lyrics = d.get("lyrics") if isinstance(d.get("lyrics"), str) else ""
        return cls(name(d["id"]), text(d.get("title"), 100) or "Untitled", " + ".join(genres), number(d["seconds"], 0, 3600), number(d["gain"], 0, 4), round(number(d["bpm"], 0, 400)), text(d.get("key"), 20), lyrics[:6000])


class Station:
    """One link, one connection. A stranger may have made it, so nothing it says is taken for granted."""

    def __init__(self, address: str, mixer: Mixer, code: str = ""):
        self.address, self.mixer, self._code = address, mixer, code
        self.remote = False              # the host let us use the controls
        self.talks = False               # and talk to the RJ. Radios from before 1.3 only take requests
        self.liked: bool | None = None   # the thumb this song has
        self.song: Song | None = None
        self.coming: Song | None = None
        self.paused = False
        self.hosts: list[str] = []
        self.listeners, self.together = 0, False
        self.queue: list[tuple[str, str]] = []   # titles, and who added them
        self.songs: list[tuple[str, str]] = []   # when listening together: what can be added, as (key, title)
        self.on_change: Callable[[], None] = lambda: None  # another song, a pause or a thumb
        self.on_news: Callable[[dict], None] = lambda news: None  # about the last request
        self.on_gone: Callable[[str], None] = lambda why: None
        self._skew = self._frozen = 0.
        self._cue, self._agreed, self._jumps = None, "", 0
        self._loaded: dict[str, asyncio.Task] = {}
        self._streams: dict[str, tuple[Line, Doubler]] = {}
        self._hushed: deque[str] = deque(maxlen=60)
        self._jobs: set[asyncio.Task] = set()
        self._first: asyncio.Future = asyncio.get_running_loop().create_future()
        self._answer: asyncio.Future | None = None
        self._asking = asyncio.Lock()
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._http: aiohttp.ClientSession | None = None
        self._main: asyncio.Task | None = None

    # ---- coming and going ----

    async def open(self) -> None:
        """Connect, and wait until there is something to play."""
        async def stay(*_):
            raise aiohttp.ClientError("a station doesn't send people elsewhere")
        trace = aiohttp.TraceConfig()
        trace.on_request_redirect.append(stay)
        self._http = aiohttp.ClientSession(trace_configs=[trace], timeout=aiohttp.ClientTimeout(total=90, connect=15), cookie_jar=aiohttp.DummyCookieJar())
        self._main = asyncio.create_task(self._stay())
        try:
            await asyncio.wait_for(asyncio.shield(self._first), 25)
        except (TimeoutError, NotThere) as e:
            await self.close()
            raise e if isinstance(e, NotThere) else NotThere("That station isn't on the air. A link stops working when its host stops, and they get a new one next time.") from None

    async def close(self) -> None:
        tasks = [t for t in (self._main, *self._jobs, *self._loaded.values()) if t and t is not asyncio.current_task()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if not self._first.done():
            self._first.cancel()
        if self._http:
            await self._http.close()
        self._loaded.clear()

    async def _stay(self) -> None:
        seen, wait = time.monotonic(), 1.5
        while True:
            try:
                async with self._http.ws_connect(f"{self.address}/ws", origin=self.address, max_msg_size=MOST_MESSAGE, heartbeat=25) as ws:
                    self._ws = ws
                    if self._code:
                        await ws.send_str(json.dumps({"code": self._code}))
                    async for message in ws:
                        if message.type != aiohttp.WSMsgType.TEXT:
                            break
                        if self._hear(message.data):
                            seen, wait = time.monotonic(), 1.5
            except NotThere as e:
                self._gone(str(e))
                return
            except (aiohttp.ClientError, OSError, TimeoutError):
                pass
            finally:
                self._ws = None
            if time.monotonic() - seen > PATIENCE_S:
                self._gone("The station went off the air.")
                return
            await asyncio.sleep(wait * random.uniform(.7, 1.3))
            wait = min(wait * 2, 20)

    def _gone(self, why: str) -> None:
        if self._first.done():
            self.on_gone(why)
        else:
            self._first.set_exception(NotThere(why))

    def _job(self, work) -> None:
        task = asyncio.create_task(work)
        self._jobs.add(task)
        task.add_done_callback(self._jobs.discard)

    # ---- what the station says ----

    def _hear(self, raw: str) -> bool:
        """Whether it made sense."""
        try:
            m = json.loads(raw)
            kind = m["kind"]
            if "time" in m:
                self._skew = number(m["time"], 0, 1e11) - time.time()
            if kind == "snapshot":
                self._snapshot(m)
            elif kind == "voice":
                self._job(self._line(line := Line(name(m["id"]), quick=m.get("quick") is True), line.id))
                self.mixer.say(line)
            elif kind == "speech":
                self._speech(name(m["id"]), m["sound"])
            elif kind == "speech_end":
                if found := self._streams.pop(m["id"], None):
                    found[0].done = True
            elif kind == "hush":
                self._hushed.extend(self._streams)
                self._streams.clear()
                self.mixer.hush()
            elif kind == "ask":
                self._told({"state": text(m.get("state"), 20), "words": text(m.get("words")), "seconds": m.get("seconds") if isinstance(m.get("seconds"), int) else 0, **(reply(m) if m.get("state") == "said" else {})})
            elif kind == "full":
                raise NotThere("That station has a full house. Try again later.")
            return True
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return False

    def _snapshot(self, m: dict) -> None:
        now, after = m["now"], m.get("next")
        song, coming = Song.read(now["track"]), Song.read(after["track"]) if after else None
        plan = {k: number(now[k], 0, 1e11) for k in ("began", "in_at", "fade_s")}
        join = now.get("join") and name(now["join"]["id"])
        then = None
        if after:
            change = after["change"]
            then = {"at": number(after["at"], 0, 1e11), "join": after.get("join") and name(after["join"]["id"]), **{k: number(change[k], 0, 3600) for k in ("out_at", "in_at", "fade_s")},
                    "voices": [(name(v["id"]), number(v.get("after") or 0, 0, 60)) for v in (after.get("voices") or [])[:20]]}
        soon = m.get("soon") and name(m["soon"]["id"])
        remote = m.get("remote") if isinstance(m.get("remote"), dict) else None
        liked = remote["liked"] if remote and isinstance(remote.get("liked"), bool) else None
        before = (self.song and self.song.id, self.coming and self.coming.id, self.paused, self.remote, self.liked)
        self.remote, self.liked, self.talks = remote is not None, liked, bool(remote and remote.get("talk") is True)
        self.song, self.coming, self.paused, self._frozen = song, coming, bool(m["paused"]), number(m["time"], 0, 1e11)
        self.hosts = [text(h, 30) for h in m.get("hosts") or []][:2] if m.get("rj") != "off" else []
        self.listeners, self.together = int(number(m.get("listeners", 0), 0, 999)), m.get("together") is True
        self.queue = [(text(q.get("title"), 100), text(q.get("by"), 30)) for q in (m.get("queue") or [])[:30]]
        self.songs = [(text(s.get("key"), 40), text(s.get("title"), 100)) for s in (m.get("songs") or [])[:1000]]
        self._follow(now["cue"], plan, join, then, soon)
        if not self._first.done():
            self._first.set_result(None)
        if before != (song.id, coming and coming.id, self.paused, self.remote, self.liked):
            self.on_change()

    def _speech(self, id_: str, sound: str) -> None:
        if id_ in self._hushed:
            return
        if id_ not in self._streams:
            if len(self._streams) > 8:
                return
            self._streams[id_] = (Line(id_), Doubler())
            self.mixer.say(self._streams[id_][0])
        line, doubler = self._streams[id_]
        raw = base64.b64decode(sound)
        line.add(doubler(np.frombuffer(raw[:len(raw) // 2 * 2], "<i2") / 32768))

    # ---- and what that means for the sound: the same steps as in web/player.js ----

    def _at(self, moment: float) -> int:
        """Where the music is at that moment on the station's clock."""
        return self.mixer.at(moment - (self._frozen if self.paused else time.time() + self._skew))

    def _follow(self, cue, plan: dict, join: str | None, then: dict | None, soon: str | None) -> None:
        song, coming = self.song, self.coming
        ids = [i for i in (song.id, join, coming and coming.id, then and then["join"]) if i]
        jumped, self._cue = self._cue is not None and cue != self._cue, cue
        self.mixer.paused = self.paused
        heard, should = self.mixer.heard(song.id), plan["in_at"] + (self._frozen if self.paused else time.time() + self._skew) - plan["began"]
        if not jumped and heard is not None and abs(heard - should) > AGREE_S:  # Discord was away for a moment, for instance
            jumped, self._agreed = True, ""
        if not jumped:
            self.mixer.keep_only(ids)
        agreed = f"{coming.id} {cue}" if coming else ""
        change = then if coming and agreed != self._agreed else None
        if change:
            self._agreed = agreed
        self._job(self._carry_out(cue, song, plan, None if jumped else join, jumped, coming, change))
        for id_ in filter(None, (soon, *ids)):
            self._load(id_)  # a head start
        for id_ in [i for i in self._loaded if i not in (*ids, soon) and i not in self.mixer.voices]:
            self._loaded.pop(id_)

    async def _carry_out(self, cue, song: Song, plan: dict, join: str | None, jumped: bool, coming: Song | None, change: dict | None) -> None:
        try:
            if jumped:
                await self._jump(song, plan)
            else:
                await self._play(song, plan, join)
            if change and cue == self._cue:  # unless somebody has skipped since
                await self._change(song, coming, change)
        except (aiohttp.ClientError, OSError, TimeoutError, ValueError, RuntimeError) as e:  # soundfile's errors are RuntimeErrors
            print(f"A song couldn't be loaded: {type(e).__name__}", flush=True)
            if change:
                self._agreed = ""

    def _load(self, id_: str, longest_s: float = 900) -> asyncio.Task:
        if id_ not in self._loaded:
            task = self._loaded[id_] = asyncio.create_task(self._fetch(id_, longest_s))
            task.add_done_callback(lambda t: (t.cancelled() or t.exception()) and self._loaded.get(id_) is t and self._loaded.pop(id_))  # allow another try
        return self._loaded[id_]

    async def _fetch(self, id_: str, longest_s: float) -> np.ndarray:
        async with self._http.get(f"{self.address}/audio/{id_}") as r:
            r.raise_for_status()
            data = bytearray()
            async for piece in r.content.iter_chunked(1 << 16):
                data += piece
                if len(data) > MOST_BYTES:
                    raise ValueError("too big for a song")
        return await asyncio.to_thread(decode, bytes(data), longest_s)

    async def _both(self, song: Song, join: str | None):
        async def bridge():
            try:
                return await asyncio.shield(self._load(join)) if join else None
            except (aiohttp.ClientError, OSError, TimeoutError, ValueError, RuntimeError):
                return None
        jumps = self._jumps
        self.mixer.expect(song.id)
        try:
            sound, between = await asyncio.gather(asyncio.shield(self._load(song.id)), bridge())
        except BaseException:
            self.mixer.give_up(song.id)
            raise
        return (sound, between) if jumps == self._jumps and self.mixer.expects(song.id) else None  # else it isn't wanted any more

    async def _play(self, song: Song, plan: dict, join: str | None) -> None:
        """Tune in to what's on now, part-way through if need be."""
        if song.id in self.mixer.voices or not (got := await self._both(song, join)):
            return
        (sound, between), when = got, self._at(plan["began"])
        if between is not None and when > self.mixer.at(.3):
            if self.mixer.start(join, between, 1, when - len(between), 0, JOIN_S):
                self.mixer.end(join, when, JOIN_S)
        self.mixer.start(song.id, sound, song.gain, when, plan["in_at"], JOIN_S if between is not None else plan["fade_s"])

    async def _jump(self, song: Song, plan: dict) -> None:
        """The host skipped or moved within the song: everything else stops."""
        self._jumps += 1
        mine = self._jumps
        self.mixer.drop_talk()
        try:
            await asyncio.shield(self._load(song.id))  # the old song plays until the new one can
        finally:
            if mine == self._jumps:
                self.mixer.leave(list(self.mixer.voices), max(self._at(plan["began"]), self.mixer.pos), plan["fade_s"])
        if mine == self._jumps:
            await self._play(song, plan, None)

    async def _change(self, old: Song, song: Song, change: dict) -> None:
        """Leave the old song at exactly the right place, and carry on with the next."""
        if song.id in self.mixer.voices or not (got := await self._both(song, change["join"])):
            return
        (sound, between), when = got, self._at(change["at"])
        if playing := self.mixer.voices.get(old.id):  # count from the song itself: far more exact than two computers' clocks
            exact = playing.start + round(change["out_at"] * RATE) - playing.offset
            when = exact if abs(exact - when) < AGREE_S * RATE else when
        if between is None:
            self.mixer.end(old.id, when, change["fade_s"])
            self.mixer.start(song.id, sound, song.gain, when, change["in_at"], change["fade_s"])
            return
        self.mixer.end(old.id, when, JOIN_S)
        seam = round(JOIN_S * RATE)
        if self.mixer.start(change["join"], between, 1, when, 0, JOIN_S):
            self.mixer.end(change["join"], when + len(between) - seam, JOIN_S)
        if change["voices"]:
            lines = [Line(i, link=True) for i, _ in change["voices"]]
            for line in lines:
                self._job(self._line(line, line.id))
            self.mixer.talk(lines, when + round(change["voices"][0][1] * RATE))
        self.mixer.start(song.id, sound, song.gain, when + len(between) - seam, max(0, change["in_at"] - JOIN_S), JOIN_S)

    async def _line(self, line: Line, id_: str) -> None:
        try:
            line.add((await self._fetch(id_, LONGEST_LINE_S))[:, 0].astype(np.float32) / 32768)
        except (aiohttp.ClientError, OSError, TimeoutError, ValueError, RuntimeError):
            pass
        finally:
            line.done = True

    # ---- what people in the channel can send back ----

    def _told(self, news: dict) -> None:
        if self._answer and not self._answer.done() and news["state"] not in LATER:
            self._answer.set_result(news)
        else:
            self.on_news(news)

    async def _send(self, what: dict, patience: float = ANSWER_S) -> dict:
        """Send it, and wait for what the station has to say about it."""
        async with self._asking:
            if self._ws is None or self._ws.closed:
                raise NotThere("I've lost the station for a moment. Try again in a bit.")
            self._answer = asyncio.get_running_loop().create_future()
            try:
                await self._ws.send_str(json.dumps(what))
                return await asyncio.wait_for(self._answer, patience)
            except (TimeoutError, aiohttp.ClientError, OSError):
                raise NotThere("The station didn't answer. Try again in a bit.") from None
            finally:
                self._answer = None

    async def ask(self, wish: str) -> dict:
        return await self._send({"ask": wish[:140]})

    async def say(self, words: str, by: str) -> dict:
        """To the RJ, as if it were typed on the host's own page."""
        return await self._send({"say": words[:500], "by": by[:40]}, REPLY_S)

    async def add(self, key: str) -> dict:
        return await self._send({"add": key})

    async def introduce(self, as_: str) -> None:
        """When friends listen together, they see who added what."""
        if self.together and self._ws and not self._ws.closed:
            await self._ws.send_str(json.dumps({"name": as_}))

    async def control(self, what: str) -> bool:
        """The host's own buttons: pause, resume, next, previous, like, dislike or unlike, for the song that's on."""
        if not self.remote or self._ws is None or self._ws.closed:
            return False
        await self._ws.send_str(json.dumps({"control": what, "song": self.song.id}))
        return True

    async def skip(self) -> bool:
        """Vote to skip. Only when listening together: on a station, the host decides."""
        if not self.together or self._ws is None or self._ws.closed:
            return False
        await self._ws.send_str('{"skip": true}')
        return True
