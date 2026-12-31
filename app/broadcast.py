"""Going live: other people listen along through a link, and send in requests.

There are two kinds. On a station, people listen and send requests, and the owner decides. Listening together is for friends: they also
see what's coming, add songs from the owner's collection, take their own out again, and vote to skip.

They get a server of their own. It has the listeners' page, the sound that is on air, and a handful of messages they can send, each
checked in `_do`. Nothing else that controls the radio exists there, so there is nothing to find. What they are told is picked field by field below.
"""

import asyncio
import hashlib
import json
import re
import secrets
import time
import uuid
from collections import OrderedDict, deque
from contextlib import contextmanager
from urllib.parse import urlparse

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from .audio import as_mp3
from .callers import LONGEST, Ask, Callers, Wish, together
from .genres import NEAREST
from .places import WEB
from .safety import problem
from .station import Station
from .tunnel import NoTunnel, Tunnel

FILES = {"": "listen.html"} | {n: n for n in ("listen.js", "entrance.js", "listen.css", "style.css", "player.js", "echo.js", "colours.js", "words.js", "wave.js", "volume.js", "media.js", "fonts/anybody.woff2")}
MOST, MOST_PER_ADDRESS = 40, 8
ASK_EVERY_S = 20
MESSAGES = (10, 20)       # this many seconds, this many messages: more is no person typing
COLLECT_S = 20            # the first request waits this long for others to join it
BETWEEN_S = 90            # and requests that go on air by themselves leave each other this much room
COLLECT_FRIENDS_S, BETWEEN_FRIENDS_S = 5, 30
SONGS_EACH, SONGS_IN_ALL = 5, 30  # that guests can have waiting
NAME_LETTERS = 20
CONTROLS = ("pause", "resume", "next", "previous", "like", "dislike", "unlike")  # for whoever has the remote
SMALLER = .5              # how far songs are squeezed for the trip: about 130 kbit/s
SONG = ("id", "title", "url", "genre", "blend", "seconds", "gain", "bpm", "key", "vocals", "parts", "instruments", "lines", "lyrics")
VOICE = ("id", "url", "seconds", "host", "text", "after", "quick")
PASSED_ON = {"voice": VOICE, "speech": ("id", "host", "sound"), "speech_end": ("id",), "caption": ("id", "host", "text"), "hush": ()}
WORTH_A_LOOK = {"now", "next", "buffer", "paused", "resumed", "rj", "hosts", "settings", "renamed", "broadcast", "tuned", "liked"}
SAFE = {"Content-Security-Policy": "default-src 'self'; connect-src 'self'; img-src 'self' data:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}


def only(names: tuple[str, ...], thing: dict) -> dict:
    return {k: thing[k] for k in names if k in thing}


class Person:
    def __init__(self, address: str):
        self.id, self.address, self.asked_at, self.messages, self.name = uuid.uuid4().hex, address, float("-inf"), deque(maxlen=MESSAGES[1]), ""
        self.remote = False  # knows the code that comes with the link for Discord
        self.news: asyncio.Queue = asyncio.Queue(maxsize=20)  # what only they are told

    def tell(self, **what) -> None:
        if not self.news.full():
            self.news.put_nowait({"kind": "ask", **what})


def tidy_name(raw: object) -> str:
    """What a guest calls themselves: a few letters, and nothing rude."""
    name = " ".join(re.sub(r"[^\w' .-]|_", " ", raw if isinstance(raw, str) else "").split())[:NAME_LETTERS].strip()
    return "" if not name or problem(name, clean=True) else name


def song_key(file: str) -> str:
    """Names a saved song without giving away where it is."""
    return hashlib.sha256(file.encode()).hexdigest()[:16]


class OwnServer(uvicorn.Server):
    @contextmanager
    def capture_signals(self):  # Ctrl+C is the radio's business
        yield


class Broadcast:
    def __init__(self, station: Station, tunnel: Tunnel | None = None):
        self.station, self.tunnel = station, tunnel or Tunnel()
        self.callers = Callers(lambda: station.providers.language)
        self.state, self.address, self.trouble = "off", "", ""  # off, starting or live
        settings = station._remembered()
        self.kind = "together" if settings.get("live_kind") == "together" else "station"
        self._auto = {"station": bool(settings.get("auto_requests", False)), "together": bool(settings.get("auto_together", True))}  # friends don't need permission
        self._skips: tuple[str, set[str]] = ("", set())     # for which song, and who
        self.people: dict[str, Person] = {}
        self._code = ""                                     # a new one every time
        self.app = self._make_app()
        self._server: OwnServer | None = None
        self._tasks: list[asyncio.Task] = []
        self._given: deque[str] = deque(maxlen=80)          # the only sounds listeners can fetch
        self._small: OrderedDict[str, asyncio.Task] = OrderedDict()  # and those, made smaller
        self._topics: list[str] = []                        # what listeners had the songs be about
        self._last = float("-inf")
        self._turn = asyncio.Lock()

    # ---- the owner's side ----

    @property
    def auto(self) -> bool:
        return self._auto[self.kind]

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        self.station._remember(live_kind=kind)
        self._changed()

    def public(self) -> dict:
        asks, all_of_it = self.callers.waiting, together(self.callers.waiting)
        return {"state": self.state, "address": self.address, "remote": f"{self.address}/#remote={self._code}" if self.state == "live" else "", "trouble": self.trouble, "auto": self.auto, "kind": self.kind, "listeners": len(self.people), "names": [p.name for p in self.people.values()], "skips": self._votes(),
                "summary": all_of_it.summary() if all_of_it else "", "asks": [{"id": a.id, "text": a.text, "read_as": a.wish.words()} for a in asks]}

    def _changed(self) -> None:
        self.station._publish("broadcast")

    async def go_live(self) -> None:
        async with self._turn:
            if self.state != "off":
                return
            self.state, self.trouble, self._code = "starting", "", secrets.token_urlsafe(18)
            self._changed()
            try:
                port = await self._serve()
                self.address = await self.tunnel.open(port, self._lost)
                self.state = "live"
                self._tasks.append(asyncio.create_task(self._accept_by_itself()))
            except NoTunnel as e:
                await self._close(str(e))
            except BaseException:
                await self._close("Going live didn't work")
                raise
            self._changed()

    async def stop(self, why: str = "") -> None:
        async with self._turn:
            if self.state != "off":
                await self._close(why)
                self._changed()

    def _lost(self) -> None:
        if self.state == "live":
            self._ending = asyncio.create_task(self.stop("The connection was lost. Go live again for a new link"))

    async def _serve(self) -> int:
        server = self._server = OwnServer(uvicorn.Config(self.app, host="127.0.0.1", port=0, log_level="warning", access_log=False, lifespan="off", proxy_headers=False, server_header=False,
                                                         ws_max_size=2048, ws_max_queue=4, limit_concurrency=300, timeout_graceful_shutdown=2))
        self._tasks.append(asyncio.create_task(server.serve()))
        while not server.started:
            if self._tasks[-1].done():
                raise NoTunnel("The listeners' page couldn't start")
            await asyncio.sleep(.02)
        return server.servers[0].sockets[0].getsockname()[1]

    async def _close(self, why: str) -> None:
        self.state, self.address, self.trouble, self._code = "off", "", why, ""
        await self.tunnel.close()
        if self._server:
            self._server.should_exit = True
        serving, *others = self._tasks or [None]
        for task in others:
            task.cancel()
        await asyncio.gather(*(t for t in self._tasks if t), return_exceptions=True)
        self._tasks, self._server = [], None
        self.people.clear()
        self.callers.clear()
        self._small.clear()

    def set_auto(self, on: bool) -> None:
        self._auto[self.kind] = on
        self.station._remember(**{"auto_requests" if self.kind == "station" else "auto_together": on})
        self._changed()

    def accept(self, ask: str | None = None, by_itself: bool = False) -> dict | None:
        """Put one request on air, or what everybody together asks for. None if there's nothing to accept."""
        asks = [a for a in self.callers.waiting if ask in (None, a.id)]
        verdict = together(asks, by_itself)
        if not verdict:
            return None
        patch = verdict.patch(self.station.state, self._topics)
        result = self.station.tune(patch)
        if result["changes"]:
            self.station._asked(f"listeners who sent in requests: {verdict.words(topic=False) or 'a song about something of theirs'}")
        if verdict.wish.topic:
            self._topics = [verdict.wish.topic]
        served = [a for a in asks if verdict.suits(a.wish)]
        self._answer(served, "coming" if result["changes"] else "playing")
        self._last = time.monotonic()
        return {"words": verdict.words(), "changes": result["changes"]}

    def dismiss(self, ask: str | None = None) -> bool:
        asks = [a for a in self.callers.waiting if ask in (None, a.id)]
        self._answer(asks, "no")
        return bool(asks)

    def _answer(self, asks: list[Ask], state: str) -> None:
        self.callers.drop(asks)
        for a in asks:
            if a.who in self.people:
                self.people[a.who].tell(state=state, words=a.wish.words())
        self._changed()

    def _ripe(self) -> bool:
        """Whether it's time for the requests to go on air by themselves: never while another change is still on its way."""
        asks, now = self.callers.waiting, time.monotonic()
        collect, between = (COLLECT_FRIENDS_S, BETWEEN_FRIENDS_S) if self.kind == "together" else (COLLECT_S, BETWEEN_S)
        return bool(self.auto and asks and now - min(a.at for a in asks) >= collect and now - self._last >= between
                    and self.station._awaited is None and not self.station.paused)

    async def _accept_by_itself(self) -> None:
        while True:
            await asyncio.sleep(1)
            if self._ripe():
                self.accept(by_itself=True)

    # ---- the listeners' side ----

    def _song(self, track: dict) -> dict:
        self._given.append(track["id"])
        return only(SONG, track)

    def _bridge(self, join: dict | None) -> dict | None:
        if join:
            self._given.append(join["id"])
        return join and only(("id", "url", "seconds"), join)

    def _voice(self, voice: dict) -> dict:
        self._given.append(voice["id"])
        return only(VOICE, voice)

    def _votes(self) -> dict:
        """To skip the song that's on: more than half of the guests."""
        song, who = self._skips
        return {"have": len(who & self.people.keys()) if self.station.now and song == self.station.now.track.id else 0, "need": len(self.people) // 2 + 1}

    def _shared(self, person: Person | None) -> dict:
        """What only friends who listen together get to see: what's coming, and the songs they can add."""
        if self.kind != "together":
            return {}
        waiting = [{"id": t.id, "title": t.title, "genre": t.played_as.genre, "seconds": t.analysis.end, "by": t.by[1] if t.by else "", "mine": bool(person and t.by and t.by[0] == person.id)} for t in self.station.queue]
        song, who = self._skips
        return {"queue": waiting, "songs": [{"key": song_key(s.file), "title": s.title, "genre": s.genre} for s in self.station.library.everything], "names": [p.name for p in self.people.values()],
                "you": person.name if person else "", "skips": {**self._votes(), "mine": bool(person and song == self.station.now.track.id and person.id in who)}}

    def snapshot(self, person: Person | None = None) -> dict:
        """All that listeners are told about the radio."""
        s, soon = self.station.snapshot(), self.station.queue[0] if self.station.queue else None
        now, after = s["now"], s["next"]
        genres = {g for t in (now["track"], after and after["track"]) if t for g in (t["genre"], *t["blend"])}
        if soon:
            self._given.append(soon.id)
        return {"kind": "snapshot", "time": s["time"], "paused": s["paused"], "rj": s["rj"], "hosts": [h["name"] for h in s["hosts"]], "listeners": len(self.people), "together": self.kind == "together", **self._shared(person),
                **({"remote": {"liked": self.station.now.track.liked}} if person and person.remote else {}),
                "now": {**only(("began", "in_at", "cue", "fade_s"), now), "track": self._song(now["track"]), "join": self._bridge(now["join"])},
                "next": after and {**only(("change", "at"), after), "track": self._song(after["track"]), "join": self._bridge(after["join"]), "voices": [self._voice(v) for v in after["voices"]]},
                "soon": soon and {"id": soon.id, "url": f"/audio/{soon.id}"}, "nearest": {g: NEAREST[g] for g in genres if g in NEAREST}}

    def _event(self, event: dict) -> dict | None:
        names = PASSED_ON.get(event["kind"])
        if names is None:
            return None
        if event["kind"] == "voice":
            self._given.append(event["id"])
        return {**only(("kind", "time"), event), **only(names, event)}

    async def _sound(self, id_: str) -> bytes | None:
        """A song or a line as a small MP3, made once for everybody."""
        path = self.station.audio_file(id_) if id_ in self._given else None
        if path is None or not path.exists():
            return None
        if id_ not in self._small:
            self._small[id_] = asyncio.create_task(asyncio.to_thread(as_mp3, path, SMALLER))
            while len(self._small) > 12:
                self._small.popitem(last=False)
        try:
            return await asyncio.shield(self._small[id_])
        except (OSError, RuntimeError):
            self._small.pop(id_, None)
            return None

    async def _asked(self, person: Person, said: object) -> None:
        now = time.monotonic()
        if not isinstance(said, str) or not said.strip() or len(said) > LONGEST:
            return
        if (wait := ASK_EVERY_S - (now - person.asked_at)) > 0:
            person.tell(state="wait", seconds=round(wait) or 1)
            return
        person.asked_at = now
        wish: Wish = await self.callers.read(said)
        if person.id not in self.people:
            return
        if not wish:
            person.asked_at = min(now, now - ASK_EVERY_S + 5)  # let them try again soon
            person.tell(state="unclear")
        elif not self.callers.add(person.id, person.address, said, wish):
            person.tell(state="full")
        else:
            person.tell(state="waiting", words=wish.words())
            self._changed()

    async def _hear(self, person: Person, ws: WebSocket) -> None:
        while True:
            message = await ws.receive_text()
            now = time.monotonic()
            if len(person.messages) == MESSAGES[1] and now - person.messages[0] < MESSAGES[0]:
                return
            person.messages.append(now)
            try:
                said = json.loads(message)
            except (ValueError, RecursionError):
                return
            if not isinstance(said, dict):
                continue
            if "ask" in said:
                await self._asked(person, said["ask"])
            elif "code" in said:
                person.remote = bool(self._code) and isinstance(said["code"], str) and secrets.compare_digest(said["code"].encode(), self._code.encode())
                self._changed()
            elif "control" in said:
                if person.remote:
                    self._control(said["control"], said.get("song"))
            elif self.kind == "together":
                self._do(person, said)

    def _control(self, what: object, song: object) -> None:
        """The buttons on Discord. They name the song they were pressed for, so two people skipping at once skip one song."""
        station = self.station
        if what not in CONTROLS or song != station.now.track.id:
            return
        if what in ("pause", "resume", "next", "previous"):
            getattr(station, what)()
        else:
            station.like(song, {"like": True, "dislike": False}.get(what))

    def _do(self, person: Person, said: dict) -> None:
        """What friends can do besides asking."""
        station = self.station
        if "name" in said:
            wanted = tidy_name(said["name"])
            others = {p.name.lower() for p in self.people.values() if p is not person}
            if not wanted or wanted.lower() in others:
                person.tell(state="name")
                return
            person.name = wanted
            for t in station.queue:
                if t.by and t.by[0] == person.id:
                    t.by = (person.id, wanted)
        elif "add" in said:
            song = next((s for s in station.library.everything if song_key(s.file) == said["add"]), None)
            theirs = [t for t in station.queue if t.by]
            if song is None:
                return
            if any(t.title == song.title for t in station.queue):
                person.tell(state="there", words=song.title)
                return
            if sum(t.by[0] == person.id for t in theirs) >= SONGS_EACH or len(theirs) >= SONGS_IN_ALL:
                person.tell(state="plenty", words=str(SONGS_EACH))
                return
            title = station.queue_up(song.title, by=(person.id, person.name))
            person.tell(state="added" if title else "on", words=song.title)
        elif "drop" in said:
            if any(t.id == said["drop"] and t.by and t.by[0] == person.id for t in station.queue):
                station.remove(said["drop"])
            return
        elif said.get("skip") is True:
            song = station.now.track.id
            if self._skips[0] != song:
                self._skips = (song, set())
            self._skips[1].add(person.id)
            votes = self._votes()
            if votes["have"] >= votes["need"] and not station.paused:
                self._skips = ("", set())
                station.next()
        else:
            return
        self._changed()

    async def _inform(self, person: Person, ws: WebSocket, events: asyncio.Queue) -> None:
        await ws.send_json(self.snapshot(person))
        while True:
            event = await events.get()
            if passed := self._event(event):
                await ws.send_json(passed)
            elif event["kind"] in WORTH_A_LOOK and not any(e["kind"] in WORTH_A_LOOK for e in list(events._queue)):
                await ws.send_json(self.snapshot(person))
            if not self.station.is_listening(events):
                return  # fell too far behind: the page will reconnect

    async def _reply(self, person: Person, ws: WebSocket) -> None:
        while True:
            await ws.send_json(await person.news.get())

    def _make_app(self) -> FastAPI:
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @app.middleware("http")
        async def careful(request: Request, call_next):
            response = await call_next(request)
            response.headers.update(SAFE)
            return response

        @app.get("/audio/{audio_id}")
        async def audio(audio_id: str):
            sound = await self._sound(audio_id)
            if sound is None:
                raise HTTPException(404)
            return Response(sound, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=600"})

        @app.websocket("/ws")
        async def ws(ws: WebSocket):
            origin, address = ws.headers.get("origin"), ws.headers.get("cf-connecting-ip") or (ws.client.host if ws.client else "")
            if origin is None or urlparse(origin).netloc != ws.headers.get("host"):
                await ws.close(1008)
                return
            await ws.accept()
            if len(self.people) >= MOST or sum(p.address == address for p in self.people.values()) >= MOST_PER_ADDRESS:
                await ws.send_json({"kind": "full"})
                await ws.close(1013)
                return
            person = Person(address)
            person.name = next(name for n in range(1, MOST + 2) if (name := f"Guest {n}") not in {p.name for p in self.people.values()})
            self.people[person.id] = person
            events = self.station.subscribe()
            self._changed()
            tasks = [asyncio.create_task(t) for t in (self._inform(person, ws, events), self._reply(person, ws), self._hear(person, ws))]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                self.station.unsubscribe(events)
                if self.people.pop(person.id, None):
                    self._changed()
                for result in await asyncio.gather(*tasks, return_exceptions=True):
                    if isinstance(result, Exception) and not isinstance(result, (WebSocketDisconnect, RuntimeError)):
                        raise result
                try:
                    await ws.close(1000)
                except (RuntimeError, WebSocketDisconnect):
                    pass  # they left first

        @app.get("/{name:path}")
        async def page(name: str):
            if name not in FILES:
                raise HTTPException(404)
            return FileResponse(WEB / FILES[name], headers={"Cache-Control": "no-cache"})

        return app
