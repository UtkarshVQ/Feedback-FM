"""Going live: other people listen along through a link, and send in requests.

There are two kinds. On a station, which can also be on the public list (see directory.py), people listen and send requests, and the owner decides. Listening together is for friends: they get the
owner's own page, and what they press there happens on the owner's radio. If the owner would rather keep the controls, friends only see
what's coming, add songs from the owner's collection, take their own out again, and vote to skip.

They get a server of their own. It has the listeners' page, the sound that is on air, and a handful of messages they can send, each
checked in `_do`. For friends who share the controls it also passes on what is listed in `SHARED`, and nothing else: see `_pass_on`.
What anybody is told is picked field by field below.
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

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from .audio import as_mp3
from . import directory
from .callers import LONGEST, Ask, Callers, Wish, together
from .ears import MAX_S
from .ears import RATE as EAR_RATE
from .genres import NEAREST
from .places import WEB
from .safety import problem
from .station import FRIEND, Station
from .tunnel import NoTunnel, Tunnel

FILES = {"": "listen.html"} | {n: n for n in ("listen.js", "aside.js", "flow.js", "motion.js", "guest.js", "entrance.js", "listen.css", "style.css", "player.js", "echo.js", "colours.js", "words.js", "wave.js", "volume.js", "media.js", "fonts/anybody.woff2")}
DESK_FILES = {n: n for n in ("app.js", "ask.js", "design.js", "drag.js", "hall.js", "live.js", "look.js", "ring.js", "settings.js", "speak.js", "stations.js", "talk.js")}  # the owner's page, for friends who share the controls
# What friends can do on the owner's page. Not here, so only for the owner: deleting, renaming, forgetting, and going live itself
SHARED = {"say", "listen", "hearing", "hush", "talking", "pause", "resume", "next", "previous", "seek", "crossfade", "voice", "tune", "add", "design", "station", "rj", "hosts", "remove", "save", "like", "play", "queue", "queue/clear", "order", "alike"}
SHARED_READS = re.compile(r"api/(kit|download)|assets/voice/[\w-]{1,80}")
SPOKEN = {"listen", "hearing"}  # sound, not settings
COSTLY = {"say", "listen", "add"}  # the AI answers these, and everybody shares its free limit
BIGGEST, BIGGEST_SOUND = 20_000, MAX_S * EAR_RATE * 2 + 4096
# What the others are told about, in words that follow a name
DID = {"pause": "paused it for everyone", "resume": "pressed play", "next": "skipped to the next song", "previous": "went back", "seek": "moved within the song", "play": "put on a song", "remove": "took a song out",
       "queue/clear": "cleared the added songs", "rj": "changed the RJ", "hosts": "changed the RJ"}
MOST, MOST_PER_ADDRESS = 40, 8
ASK_EVERY_S = 20
MESSAGES = (10, 20)       # this many seconds, this many messages: more is no person typing
PRESSES, ASKS, ASKS_IN_ALL, FILES_EACH = (10, 60), (30, 6), (60, 20), (60, 10)  # the same for the shared controls, for what the AI answers, and for downloads
COLLECT_S = 20            # the first request waits this long for others to join it
BETWEEN_S = 90            # and requests that go on air by themselves leave each other this much room
COLLECT_FRIENDS_S, BETWEEN_FRIENDS_S = 5, 30
SONGS_EACH, SONGS_IN_ALL = 5, 30  # that guests can have waiting
NAME_LETTERS = 20
STATION_LETTERS, ABOUT_LETTERS = 40, 120
SAY_SO_S, SAY_BYE_S = 60, 4  # a public station tells the list this often that it's still there
LONGEST_TALK = 500
CONTROLS = ("pause", "resume", "next", "previous", "like", "dislike", "unlike")  # for whoever has the remote
SMALLER = .5              # how far songs are squeezed for the trip: about 130 kbit/s
SONG = ("id", "title", "url", "genre", "blend", "seconds", "gain", "bpm", "key", "vocals", "parts", "instruments", "lines", "lyrics")
VOICE = ("id", "url", "seconds", "host", "text", "after", "quick")
PASSED_ON = {"voice": VOICE, "speech": ("id", "host", "sound"), "speech_end": ("id",), "caption": ("id", "host", "text"), "hush": ()}
TOLD_FRIENDS = PASSED_ON | {"listener": ("id", "text", "by"), "understood": ("id", "text", "changes", "notes", "arrives", "by"), "heard": ("id", "text", "changes", "notes", "arrives", "lines", "by"), "tuned": ("changes", "notes", "arrives", "by"),
                            "saved": ("title",), "unsaved": ("title",), "liked": ("title", "liked"), "renamed": ("title",), "ready": ("id", "title"), "rj": ("mode",), "did": ("by", "what")}
DESK = ("time", "state", "crossfade_s", "live", "gemini", "awaited", "ready", "holding", "voices", "accents", "rj", "stations", "paused", "hosts", "saved", "making", "music_ready", "can_undo")
DESK_SONG = (*SONG, "saved", "kept", "requested", "by", "liked", "band")
WAITING_SONG = ("id", "title", "url", "genre", "seconds", "gain", "requested", "by")
WORTH_A_LOOK = {"now", "next", "buffer", "paused", "resumed", "rj", "hosts", "settings", "renamed", "broadcast", "tuned", "liked"}
WORTH_A_LOOK_TO_FRIENDS = WORTH_A_LOOK | {"making", "saved", "unsaved", "stations", "ready", "heard", "understood"}
SAFE = {"Content-Security-Policy": "default-src 'self'; connect-src 'self'; img-src 'self' data:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}


def only(names: tuple[str, ...], thing: dict) -> dict:
    return {k: thing[k] for k in names if k in thing}


def crowded(times: deque[float], limit: tuple[float, int]) -> bool:
    """Count this one, unless there have been enough lately."""
    now = time.monotonic()
    while times and now - times[0] > limit[0]:
        times.popleft()
    if len(times) >= limit[1]:
        return True
    times.append(now)
    return False


class Person:
    def __init__(self, address: str):
        self.id, self.address, self.asked_at, self.messages, self.name = uuid.uuid4().hex, address, float("-inf"), deque(maxlen=MESSAGES[1]), ""
        self.key, self.full = secrets.token_urlsafe(16), False  # for the shared controls: what they show with every press, and whether they have them
        self.presses: dict[str, deque[float]] = {}
        self.outside = False  # listens from the list's page, not ours
        self.remote = False  # knows the code that comes with the link for Discord
        self.news: asyncio.Queue = asyncio.Queue(maxsize=20)  # what only they are told

    def too_many(self, what: str, limit: tuple[float, int]) -> bool:
        return crowded(self.presses.setdefault(what, deque()), limit)

    def tell(self, **what) -> None:
        if not self.news.full():
            self.news.put_nowait({"kind": "ask", **what})


def tidy_name(raw: object) -> str:
    """What a guest calls themselves: a few letters, and nothing rude."""
    name = " ".join(re.sub(r"[^\w' .-]|_", " ", raw if isinstance(raw, str) else "").split())[:NAME_LETTERS].strip()
    return "" if not name or problem(name, clean=True) else name


def tidy_words(raw: str, most: int) -> str:
    """A station's name, or the line under it, for strangers to read."""
    words = " ".join("".join(c if c.isprintable() else " " for c in raw).split())[:most].strip()
    return "" if problem(words, clean=True) else words


def song_key(file: str) -> str:
    """Names a saved song without giving away where it is."""
    return hashlib.sha256(file.encode()).hexdigest()[:16]


class OwnServer(uvicorn.Server):
    @contextmanager
    def capture_signals(self):  # Ctrl+C is the radio's business
        yield


class Broadcast:
    def __init__(self, station: Station, tunnel: Tunnel | None = None, desk: FastAPI | None = None):
        self.desk = desk  # the owner's own server, which carries out what friends press
        self._costly: deque[float] = deque()
        self._talks: set[asyncio.Task] = set()
        self.station, self.tunnel = station, tunnel or Tunnel()
        self.callers = Callers(lambda: station.providers.language)
        self.state, self.address, self.trouble = "off", "", ""  # off, starting or live
        settings = station._remembered()
        self.kind = "together" if settings.get("live_kind") == "together" else "station"
        self.share = bool(settings.get("share_controls", True))
        self._auto = {"station": bool(settings.get("auto_requests", False)), "together": bool(settings.get("auto_together", True))}  # friends don't need permission
        self.listed = bool(settings.get("listed", False))   # the owner wants to be on the public list
        self.name, self.about = tidy_words(str(settings.get("station_name", "")), STATION_LETTERS), tidy_words(str(settings.get("station_about", "")), ABOUT_LETTERS)
        self.listing, self.list_address = "", ""            # "" for not on it, "on", or why not. And where the list is
        self._was_public = self._leaving = False            # strangers may know this link
        self._say_so = asyncio.Event()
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
        if kind == "together" and self._was_public:
            raise ValueError("This link has been on the public list, so strangers may have it. Stop, switch to Listen together, and go live again: your friends then get a new one.")
        self.kind = kind
        self.station._remember(live_kind=kind)
        self._changed()

    def set_share(self, on: bool) -> None:
        self.share = on
        self.station._remember(share_controls=on)
        self._changed()

    def set_listing(self, on: bool | None = None, name: str | None = None, about: str | None = None) -> None:
        """On the public list, or off it, and what it says there."""
        for what, said, most in (("name", name, STATION_LETTERS), ("about", about, ABOUT_LETTERS)):
            if said is not None:
                words = tidy_words(said, most)
                if said.strip() and not words:
                    raise ValueError("That won't do on a public list. Try other words.")
                setattr(self, what, words)
        if on and not self.name:
            raise ValueError("Give your station a name first.")
        self.listed = (self.listed if on is None else on) and bool(self.name)
        self.station._remember(listed=self.listed, station_name=self.name, station_about=self.about)
        self._say_so.set()
        self._changed()

    @property
    def public_now(self) -> bool:
        """Whether strangers may find this station. Never one that friends share."""
        return self.listed and self.kind == "station" and self.state == "live" and not self._leaving

    def _id(self) -> str:
        """Stays the same when the link changes, so people can find the station again."""
        if not re.fullmatch(r"[a-f0-9]{32}", known := str(self.station._remembered().get("station_id", ""))):
            self.station._remember(station_id=(known := secrets.token_hex(16)))
        return known

    def card(self) -> dict:
        """What the public list shows. Nothing at all, unless the owner wants to be on it."""
        if not self.public_now:
            return {"listed": False}
        now, state = self.station.now.track, self.station.state
        self._give(now.id)
        return {"listed": True, "id": self._id(), "name": self.name, "about": self.about, "genres": list(dict.fromkeys([g for g, _ in state.blend] or [state.genre]))[:5], "moods": list(state.moods)[:5], "title": now.title, "song": now.id,
                "hosts": [h["name"] for h in self.station.snapshot()["hosts"]], "singing": state.has_vocals, "clean": state.clean_mode, "paused": self.station.paused, "listeners": len(self.people)}

    async def _stay_listed(self) -> None:
        while True:
            self._say_so.clear()
            was, wants = (self.listing, self.list_address), self.public_now
            if wants or self.listing == "on":
                self._was_public = self._was_public or wants
                try:
                    said = await directory.here(self.address)
                    why = str(said.get("why") or "")[:200] or "The list couldn't reach your station yet. It keeps trying"
                    self.listing = "" if not wants else "on" if said.get("listed") is True else why
                    self.list_address = await directory.address()
                except directory.NoList as e:
                    self.listing = str(e) if wants else ""
            elif not wants:
                self.listing = ""
            if was != (self.listing, self.list_address):
                self._changed()
            try:
                await asyncio.wait_for(self._say_so.wait(), SAY_SO_S if self.listing in ("", "on") else SAY_SO_S / 4)
                await asyncio.sleep(2.5)  # several changes at once are one
            except TimeoutError:
                pass

    @property
    def shared(self) -> bool:
        """Whether friends have the controls right now."""
        return self.share and self.kind == "together" and self.desk is not None

    def did(self, what: str) -> None:
        """Somebody pressed something that everybody hears: say who."""
        if what in DID and self.shared and self.people:
            friend = FRIEND.get()
            self.station._publish("did", by=friend[1] if friend else "", what=DID[what])

    def public(self) -> dict:
        asks, all_of_it = self.callers.waiting, together(self.callers.waiting)
        return {"state": self.state, "address": self.address, "remote": f"{self.address}/#remote={self._code}" if self.state == "live" else "", "trouble": self.trouble, "auto": self.auto, "kind": self.kind, "share": self.share, "listed": self.listed, "name": self.name, "about": self.about, "listing": self.listing, "list_link": f"{self.list_address}/#{self._id()}" if self.listing == "on" else "", "listeners": len(self.people), "names": [p.name for p in self.people.values()], "skips": self._votes(),
                "summary": all_of_it.summary() if all_of_it else "", "asks": [{"id": a.id, "text": a.text, "read_as": a.wish.words()} for a in asks]}

    def _changed(self) -> None:
        self.station._publish("broadcast")

    async def go_live(self) -> None:
        async with self._turn:
            if self.state != "off":
                return
            self.state, self.trouble, self._code, self._was_public, self.listing = "starting", "", secrets.token_urlsafe(18), False, ""
            self._changed()
            try:
                port = await self._serve()
                self.address = await self.tunnel.open(port, self._lost)
                self.state = "live"
                self._tasks += [asyncio.create_task(self._accept_by_itself()), asyncio.create_task(self._stay_listed())]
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
        if self.listing == "on" and self.address and not why:  # so nobody tunes in to nothing
            self._leaving = True
            try:
                await asyncio.wait_for(directory.here(self.address, SAY_BYE_S), SAY_BYE_S)
            except (directory.NoList, TimeoutError):
                pass
        self._leaving = self._was_public = False
        self.listing = ""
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

    def _give(self, id_: str) -> None:
        if id_ in self._given:
            self._given.remove(id_)  # it counts from now again
        self._given.append(id_)

    def _song(self, track: dict, names: tuple[str, ...] = SONG) -> dict:
        self._give(track["id"])
        return only(names, track)

    def _bridge(self, join: dict | None) -> dict | None:
        if join:
            self._give(join["id"])
        return join and only(("id", "url", "seconds"), join)

    def _voice(self, voice: dict) -> dict:
        self._give(voice["id"])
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
        return {"shared": self.shared, "queue": waiting, "songs": [{"key": song_key(s.file), "title": s.title, "genre": s.genre} for s in self.station.library.everything], "names": [p.name for p in self.people.values()],
                "you": person.name if person else "", "skips": {**self._votes(), "mine": bool(person and song == self.station.now.track.id and person.id in who)}}

    def snapshot(self, person: Person | None = None) -> dict:
        """All that listeners are told about the radio."""
        s, soon = self.station.snapshot(), self.station.queue[0] if self.station.queue else None
        now, after = s["now"], s["next"]
        genres = {g for t in (now["track"], after and after["track"]) if t for g in (t["genre"], *t["blend"])}
        if soon:
            self._give(soon.id)
        return {"kind": "snapshot", "time": s["time"], "paused": s["paused"], "rj": s["rj"], "hosts": [h["name"] for h in s["hosts"]], "listeners": len(self.people), "together": self.kind == "together", **self._shared(person),
                **({"remote": {"liked": self.station.now.track.liked, "talk": True}} if person and person.remote else {}),
                "now": {**only(("began", "in_at", "cue", "fade_s"), now), "track": self._song(now["track"]), "join": self._bridge(now["join"])},
                "next": after and {**only(("change", "at"), after), "track": self._song(after["track"]), "join": self._bridge(after["join"]), "voices": [self._voice(v) for v in after["voices"]]},
                "soon": soon and {"id": soon.id, "url": f"/audio/{soon.id}"}, "nearest": {g: NEAREST[g] for g in genres if g in NEAREST}}

    def desk_snapshot(self, person: Person) -> dict:
        """What the owner's page needs to work for a friend. The owner's taste, numbers and link for Discord stay out of it."""
        s = self.station.snapshot()
        now, after, queue = s["now"], s["next"], s["queue"]
        if queue:
            self._give(queue[0]["id"])
        return {"kind": "snapshot", **only(DESK, s), "hello": [], "you": person.name, "key": person.key, "names": [p.name for p in self.people.values()],
                "now": {**only(("began", "in_at", "cue", "fade_s"), now), "track": self._song(now["track"], DESK_SONG), "join": self._bridge(now["join"])},
                "next": after and {**only(("change", "at"), after), "track": self._song(after["track"], DESK_SONG), "join": self._bridge(after["join"]), "voices": [self._voice(v) for v in after["voices"]]},
                "queue": [only(WAITING_SONG, t) for t in queue]}

    def _event(self, event: dict, full: bool = False) -> dict | None:
        names = (TOLD_FRIENDS if full else PASSED_ON).get(event["kind"])
        if names is None:
            return None
        if event["kind"] == "voice":
            self._give(event["id"])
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
            elif person.outside:
                continue  # from there, people only ask
            elif "code" in said:
                person.remote = bool(self._code) and isinstance(said["code"], str) and secrets.compare_digest(said["code"].encode(), self._code.encode())
                self._changed()
            elif "control" in said:
                if person.remote:
                    self._control(said["control"], said.get("song"))
            elif "say" in said:
                if person.remote:
                    talk = asyncio.create_task(self._talk(person, said["say"], said.get("by")))
                    self._talks.add(talk)
                    talk.add_done_callback(self._talks.discard)
            elif self.kind == "together":
                self._do(person, said)

    async def _talk(self, person: Person, text: object, by: object) -> None:
        """Somebody on Discord talks to the RJ, as the host does on the page: with the link that hands out the controls, whatever they say counts."""
        if not isinstance(text, str) or not text.strip() or len(text) > LONGEST_TALK:
            return person.tell(state="unclear")
        if person.too_many("ai", ASKS) or crowded(self._costly, ASKS_IN_ALL):
            return person.tell(state="busy")
        FRIEND.set((person.id, tidy_name(by) or "Discord"))
        try:
            said = await self.station.say(text.strip())
        except Exception:  # they're waiting for an answer, so there has to be one
            person.tell(state="trouble")
            raise
        person.tell(state="said", lines=only(("lines",), said).get("lines") or [], changes=said.get("changes") or [], notes=said.get("notes") or [], arrives=said.get("arrives"))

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
        if person.outside and self.kind != "station":
            return
        look, worth = (self.desk_snapshot, WORTH_A_LOOK_TO_FRIENDS) if person.full else (self.snapshot, WORTH_A_LOOK)
        await ws.send_json(look(person))
        while True:
            event = await events.get()
            if person.full and not self.shared:
                await ws.send_json({"kind": "moved"})  # the owner has taken the controls back: there's another page for that
                return
            if passed := self._event(event, person.full):
                await ws.send_json(passed)
            if event["kind"] in worth and not any(e["kind"] in worth for e in list(events._queue)):
                await ws.send_json(look(person))
            if not self.station.is_listening(events):
                return  # fell too far behind: the page will reconnect

    async def _reply(self, person: Person, ws: WebSocket) -> None:
        while True:
            await ws.send_json(await person.news.get())

    async def _pass_on(self, request: Request, what: str) -> Response:
        """Something a friend pressed on the owner's page. Only what's in SHARED, and only from a page that is connected right now."""
        def no(status: int, why: str) -> Response:
            return JSONResponse({"detail": why}, status)
        writes = request.method == "POST"
        if not self.shared or not (what.removeprefix("api/") in SHARED if writes else SHARED_READS.fullmatch(what)):
            return no(404, "not here")
        if writes and urlparse(request.headers.get("origin") or "").netloc != request.headers.get("host"):
            return no(403, "not allowed")
        key = request.headers.get("x-guest") or request.query_params.get("guest") or ""
        person = next((p for p in self.people.values() if p.full and secrets.compare_digest(p.key.encode(), key.encode())), None)
        if person is None and (writes or what == "api/download"):
            return no(401, "One moment, still connecting")
        name = what.removeprefix("api/")
        if person and person.too_many("all", PRESSES):
            return no(429, "That was a lot at once. Give it a few seconds")
        if name in COSTLY and (person.too_many("ai", ASKS) or crowded(self._costly, ASKS_IN_ALL)):
            return no(429, "Let the RJ catch up first. Try again in half a minute")
        if name == "download" and person.too_many("files", FILES_EACH):
            return no(429, "That was a lot of downloads. Try again in a minute")
        body, most = bytearray(), BIGGEST_SOUND if name in SPOKEN else BIGGEST
        async for piece in request.stream():
            body += piece
            if len(body) > most:
                return no(413, "That was too long")
        if name == "design" and self._would_replace(bytes(body)):
            return no(409, "There is a station by that name already, and only the host can change it. Give yours another name")
        FRIEND.set((person.id, person.name) if person else None)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.desk, raise_app_exceptions=False), base_url="http://127.0.0.1", timeout=None) as desk:
            kind = {"Content-Type": "application/octet-stream" if name in SPOKEN else "application/json"} if writes else {}
            r = await desk.request(request.method, f"/{what}", content=bytes(body), headers=kind, params={"title": request.query_params.get("title", "")[:200]} if name == "download" else None)
        return Response(r.content, r.status_code, {k: r.headers[k] for k in ("content-type", "content-disposition") if k in r.headers})

    def _would_replace(self, body: bytes) -> bool:
        try:
            want = json.loads(body)
            return bool(want.get("save")) and self.station.stations.get(str(want.get("name"))) is not None
        except (ValueError, AttributeError, RecursionError):
            return False  # the owner's server says what's wrong with it

    def _desk_page(self) -> str:
        """The owner's page, marked as a friend's."""
        page = (WEB / "index.html").read_text(encoding="utf-8")
        head = (WEB / "listen.html").read_text(encoding="utf-8")
        card = "".join(line + "\n" for line in head.splitlines() if 'property="og:' in line)
        return re.sub(r"<title>[^<]*</title>", lambda _: f"<title>Feedback FM, together</title>\n{card}", page.replace('<body class="app"', '<body class="app friend"'), count=1)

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
            return Response(sound, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=600", "Access-Control-Allow-Origin": "*"})

        @app.get("/card")
        async def card():
            return JSONResponse(self.card(), headers={"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"})

        @app.websocket("/ws")
        async def ws(ws: WebSocket):
            await connected(ws)

        @app.websocket("/friends")
        async def friends(ws: WebSocket):
            await connected(ws, full=True)

        async def connected(ws: WebSocket, full: bool = False) -> None:
            origin, address = ws.headers.get("origin"), ws.headers.get("cf-connecting-ip") or (ws.client.host if ws.client else "")
            outside = origin is not None and urlparse(origin).netloc != ws.headers.get("host")
            if origin is None or outside and (full or not self.public_now):  # a public station can be heard from the list's page, and from the app
                await ws.close(1008)
                return
            await ws.accept()
            if len(self.people) >= MOST or sum(p.address == address for p in self.people.values()) >= MOST_PER_ADDRESS:
                await ws.send_json({"kind": "full"})
                await ws.close(1013)
                return
            if full and not self.shared:
                await ws.send_json({"kind": "moved"})
                await ws.close(1000)
                return
            person = Person(address)
            person.full, person.outside = full, outside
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

        @app.api_route("/api/{what:path}", methods=["GET", "POST"])
        async def pressed(what: str, request: Request):
            return await self._pass_on(request, f"api/{what}")

        @app.get("/assets/voice/{voice}")
        async def sample(voice: str, request: Request):
            return await self._pass_on(request, f"assets/voice/{voice}")

        @app.get("/{name:path}")
        async def page(name: str):
            fresh = {"Cache-Control": "no-cache"}
            if self.shared and name == "":
                return HTMLResponse(self._desk_page(), headers=fresh)
            files = FILES | DESK_FILES if self.shared else FILES
            if self.shared and re.fullmatch(r"[a-z]+\.js", name) and (WEB / name).is_file():
                files = {name: name}  # a page that was updated while the radio runs may ask for a part this list doesn't know, and without it nothing works
            if name not in files:
                raise HTTPException(404)
            return FileResponse(WEB / files[name], headers=fresh)

        return app
