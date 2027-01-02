"""The web server: the player page, its live updates, and what the listener sends.

Only this computer can reach it. Other people, if invited, get a separate one: see broadcast.py. Start it with scripts/start.py.
"""

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from urllib.parse import quote, urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import blind, config
from . import hosts as cast
from .audio import as_mp3
from .broadcast import Broadcast
from .ears import MAX_S, RATE, Ears, is_silent
from .genres import ALWAYS_AROUND, FOR_YOU, GENRES, HIT_OR_MISS, INSTRUMENT_GROUPS, INSTRUMENTS, MOODS, NEAREST, PUT_AWAY
from .languages import CODES
from .models import MAX_BPM, MIN_BPM, Singer, StatePatch, StationState, StationType
from .state import MAX_INSTRUMENTS, MAX_MOODS
from .own import INSTRUMENTS_WE_CAN_ADD, STYLES
from .places import ASSETS, WEB
from .station import EVERYTHING, FRIEND, Station
from .transitions import LONGEST_FADE_S
from .tunnel import Tunnel

LOCAL = {"127.0.0.1", "localhost"}


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class Song(BaseModel):
    track_id: str


class Thumb(BaseModel):
    track_id: str
    liked: bool | None  # None takes it back


class Order(BaseModel):
    ids: list[Annotated[str, Field(max_length=80)]] = Field(max_length=100)


class GoLive(BaseModel):
    on: bool | None = None
    kind: Literal["station", "together"] | None = None
    share: bool | None = None
    listed: bool | None = None
    name: str | None = Field(None, max_length=80)
    about: str | None = Field(None, max_length=240)


class Title(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class QueueUp(Title):
    first: bool = False


class Rename(Title):
    new: str = Field(min_length=1, max_length=80)


class Calibrate(BaseModel):
    two_takes: bool


class Seek(BaseModel):
    track_id: str
    position: float = Field(ge=0, allow_inf_nan=False)


class Crossfade(BaseModel):
    seconds: float = Field(ge=0, le=LONGEST_FADE_S, allow_inf_nan=False)


class Voice(BaseModel):
    host: Literal["rakim", "luna"]
    tone: str | None = Field(None, max_length=20)
    accent: str | None = Field(None, max_length=20)


class Rj(BaseModel):
    mode: Literal["on", "muted", "off"]


Short = Annotated[str, Field(max_length=80)]
Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Design(BaseModel):
    """A whole station, as put together on the page."""
    name: str = Field("", max_length=40)
    genre: str = Field(min_length=1, max_length=40)
    bpm: int = Field(ge=MIN_BPM, le=MAX_BPM)
    key: str = Field(max_length=20)
    moods: list[Short] = Field([], max_length=MAX_MOODS)
    instruments: list[Short] = Field([], max_length=MAX_INSTRUMENTS)
    exclusions: list[Short] = Field([], max_length=12)
    lead: Short = ""
    blend: list[tuple[Short, float]] = Field([], max_length=5)
    balance: list[tuple[Short, float]] = Field([], max_length=5)
    singer: Singer = "any"
    station_type: StationType = StationType.vocal
    topics: list[Short] = Field([], max_length=5)
    clean_mode: bool = False
    sound: str = Field("", max_length=160)
    lyric_style: list[Short] = Field([], max_length=3)
    language: str = Field("", max_length=24)
    save: bool = False


class Named(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class Addition(BaseModel):
    kind: Literal["genres", "instruments"]
    name: str = Field(min_length=1, max_length=40)


class Tuning(BaseModel):
    """What the page's own controls can change."""
    genre: str | None = Field(None, max_length=40)
    blend: dict[Short, Share] | None = Field(None, min_length=1, max_length=12)
    balance: dict[Short, Share] | None = Field(None, max_length=12)
    station_type: StationType | None = None
    clean_mode: bool | None = None
    add_topics: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field([], max_length=5)
    remove_topics: list[str] = Field([], max_length=10)


class Hosts(BaseModel):
    names: list[Literal["rakim", "luna"]] = Field(min_length=1)
    styles: dict[Literal["rakim", "luna"], Literal["dry", "lively"]] = {}


class Switch(BaseModel):
    on: bool


class OneOrAll(BaseModel):
    """One listener's request, or everybody's together."""
    id: str | None = Field(None, max_length=20)


class Rating(BaseModel):
    track_id: str
    choice: Literal["a", "b"]


def file_name(title: str) -> str:
    """The title itself, without what Windows won't have in a file name."""
    name = " ".join("".join(" " if c in '<>:"/\\|?*' or not c.isprintable() else c for c in title).split()).strip(" .")
    return f"{name} song" if name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10))} else name or "song"


async def ask_the_app(method: str, path: str) -> dict:
    """The app that started this radio, which also runs the Discord bot. Nothing if there isn't one."""
    if not (home := os.getenv("FEEDBACK_DESK", "")):
        return {}
    try:
        async with httpx.AsyncClient(timeout=15) as http:  # switching the bot off can take a while
            return (await http.request(method, home.rstrip("/") + path)).json()
    except (httpx.HTTPError, ValueError):
        return {}


def from_here(origin: str | None) -> bool:
    """Browsers send where a request came from. Other websites must not control the radio."""
    return origin is None or urlparse(origin).hostname in LOCAL


def create_app(station: Station | None = None, ears: Ears | None = None, tunnel: Tunnel | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.station = station or Station(config.load_providers(), state=EVERYTHING)
        app.state.ears, app.state.hearing = ears or Ears(), 0
        app.state.broadcast = Broadcast(app.state.station, tunnel, desk=app)
        await app.state.station.start()
        get_ears_ready()
        yield
        await app.state.broadcast.stop()
        await app.state.station.stop()

    def get_ears_ready(now: bool = False):
        """Without a live RJ, speech is turned into text here. Loading that takes a few seconds, so do it before it's needed."""
        load = getattr(app.state.ears, "load", None)
        if load and (now or app.state.station.rj != "on"):
            app.state.loading = asyncio.create_task(asyncio.to_thread(load))

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*LOCAL, "testserver"])

    @app.middleware("http")
    async def same_site_only(request: Request, call_next):
        if not from_here(request.headers.get("origin")):
            return JSONResponse({"detail": "not allowed"}, 403)
        response = await call_next(request)
        if not request.url.path.startswith("/audio/"):
            response.headers.setdefault("Cache-Control", "no-cache")  # or browsers go on showing the page as it was before an update
        if request.method == "POST" and response.status_code == 200:
            app.state.broadcast.did(request.url.path.removeprefix("/api/"))
        return response

    def snapshot() -> dict:
        return {**app.state.station.snapshot(), "broadcast": app.state.broadcast.public()}

    @app.get("/api/state")
    async def state():
        return snapshot()

    @app.post("/api/say")
    async def say(message: Message):
        return await app.state.station.say(message.text)

    @app.post("/api/rate")
    async def rate(rating: Rating):
        if not app.state.station.rate(rating.track_id, rating.choice):
            raise HTTPException(404, "that song has already played")
        return {"ok": True}

    async def spoken(request: Request) -> bytes:
        """What somebody said, as raw 16kHz 16-bit sound."""
        sound = bytearray()
        async for piece in request.stream():
            sound += piece
            if len(sound) > MAX_S * RATE * 2 + 4096:
                raise HTTPException(413, "that was a long one: keep it under 30 seconds")
        return bytes(sound)

    async def in_words(sound: bytes) -> str:
        try:
            return await app.state.ears.hear(sound)
        except Exception as e:
            raise HTTPException(503, "I can't hear you right now: type it instead") from e

    @app.post("/api/hearing")
    async def hearing(request: Request):
        """The words in what has been said so far, so they can be read while somebody is still talking. Nobody answers, and it stays on this computer."""
        sound = await spoken(request)
        if not sound:  # the page only says that it will want this, and loading takes a few seconds
            get_ears_ready(now=True)
            return {"text": ""}
        if app.state.hearing > 1:
            raise HTTPException(429, "one moment")  # several people talking at once: each look covers all they've said, so missing one is fine
        app.state.hearing += 1
        try:
            return {"text": (await in_words(sound))[:500]}
        finally:
            app.state.hearing -= 1

    @app.post("/api/listen")
    async def listen(request: Request):
        """Something said to the RJ."""
        sound = await spoken(request)
        if is_silent(sound):
            raise HTTPException(422, "I didn't catch that")
        if reply := await app.state.station.converse(sound):
            return reply
        text = await in_words(sound)
        if not text:
            raise HTTPException(422, "I didn't catch that")
        return await app.state.station.say(text[:500])

    @app.get("/api/app")
    async def in_the_app():
        """Where the app's own first page is, if this is running inside the app."""
        return {"home": os.getenv("FEEDBACK_DESK", "")}

    @app.get("/api/discord")
    async def discord():
        """How the owner's bot is doing. Friends don't get to see this, or to switch it."""
        bot = await ask_the_app("GET", "/api/discord")
        return {"here": bool(bot), **{k: bot[k] for k in ("token", "state", "trouble", "name", "playing", "servers") if k in bot}}

    @app.post("/api/discord/{what}")
    async def switch_discord(what: Literal["start", "stop"]):
        if not await ask_the_app("POST", f"/api/discord/{what}"):
            raise HTTPException(503, "The app that runs the bot doesn't answer")
        return await discord()

    @app.post("/api/hush")
    async def hush():
        app.state.station.hush()
        return {"ok": True}

    @app.post("/api/talking")
    async def talking():
        """The listener has pressed the button."""
        app.state.station.listen()
        return {"ok": True}

    @app.post("/api/pause")
    async def pause():
        app.state.station.pause()
        return {"ok": True}

    @app.post("/api/resume")
    async def resume():
        app.state.station.resume()
        return {"ok": True}

    @app.post("/api/next")
    async def next_song():
        app.state.station.next()
        return {"ok": True}

    @app.post("/api/previous")
    async def previous_song():
        app.state.station.previous()
        return {"ok": True}

    @app.post("/api/seek")
    async def seek(to: Seek):
        if not app.state.station.seek(to.track_id, to.position):
            raise HTTPException(409, "that song has finished")
        return {"ok": True}

    @app.post("/api/crossfade")
    async def crossfade(want: Crossfade):
        app.state.station.set_crossfade(want.seconds)
        return {"ok": True}

    @app.post("/api/voice")
    async def voice(want: Voice):
        if not app.state.station.set_voice(want.host, want.tone, want.accent):
            raise HTTPException(404, "nobody here sounds like that")
        return {"ok": True}

    @app.post("/api/tune")
    async def tune(want: Tuning):
        if not {*([want.genre] if want.genre is not None else []), *(want.blend or {})} <= {FOR_YOU, *GENRES}:
            raise HTTPException(422, "there's nothing on that frequency")
        return app.state.station.tune(StatePatch(**want.model_dump()))

    @app.get("/api/kit")
    async def kit():
        """Everything a station can be made of."""
        return {"genres": {n: {"bpm": g.bpm, "key": g.key, "moods": g.moods, "instruments": g.instruments} for n, g in GENRES.items() if n not in PUT_AWAY}, "moods": list(MOODS),
                "instruments": {k: kept for k, v in INSTRUMENT_GROUPS.items() if (kept := [i for i in v if i not in PUT_AWAY])},
                "also": {n: g.names for n, g in GENRES.items() if g.names} | {n: names for n, names in INSTRUMENTS.items() if names}, "nearest": NEAREST,
                "own": app.state.station.own.shown(), "more": {"genres": list(STYLES), "instruments": INSTRUMENTS_WE_CAN_ADD}, "hit_or_miss": sorted(HIT_OR_MISS), "always_around": sorted(ALWAYS_AROUND),
                "most": {"moods": MAX_MOODS, "instruments": MAX_INSTRUMENTS}, "bpm": [MIN_BPM, MAX_BPM], "languages": sorted(CODES)}

    @app.post("/api/add")
    async def add(want: Addition):
        """Put a genre or an instrument the music model knows on the mixer."""
        name = await app.state.station.own.add(want.kind, want.name, app.state.station.providers.language)
        if name is None:
            raise HTTPException(404, "the band doesn't know that one")
        return {"name": name}

    @app.post("/api/put-away")
    async def put_away(want: Addition):
        if not app.state.station.own.put_away(want.kind, want.name):
            raise HTTPException(404, "that isn't one you added")
        return {"ok": True}

    @app.post("/api/design")
    async def design(want: Design):
        try:
            state = StationState(**want.model_dump(exclude={"save"}))
        except ValueError as e:
            raise HTTPException(422, "that isn't a musical key") from e
        if want.save and not want.name.strip():
            raise HTTPException(422, "give it a name first")
        return app.state.station.design(state, want.save)

    @app.post("/api/station")
    async def tune_to(want: Named):
        result = app.state.station.tune_to(want.name)
        if result is None:
            raise HTTPException(404, "there's no station by that name")
        return result

    @app.post("/api/station/delete")
    async def delete_station(want: Named):
        if not app.state.station.delete_station(want.name):
            raise HTTPException(404, "there's no station by that name")
        return {"ok": True}

    @app.post("/api/rj")
    async def rj(want: Rj):
        app.state.station.set_rj(want.mode)
        get_ears_ready()
        return {"ok": True}

    @app.post("/api/remove")
    async def remove(song: Song):
        if not app.state.station.remove(song.track_id):
            raise HTTPException(404, "that song isn't waiting any more")
        return {"ok": True}

    @app.post("/api/save")
    async def save(song: Song):
        title = app.state.station.save(song.track_id)
        if title is None:
            raise HTTPException(404, "that song is gone")
        return {"title": title}

    @app.post("/api/like")
    async def like(thumb: Thumb):
        if not app.state.station.like(thumb.track_id, thumb.liked):
            raise HTTPException(404, "that song is gone")
        return {"ok": True}

    @app.post("/api/taste/forget")
    async def forget_taste():
        app.state.station.forget_taste()
        return {"ok": True}

    @app.post("/api/unsave")
    async def unsave(song: Title):
        if not app.state.station.unsave(song.title):
            raise HTTPException(404, "that song isn't saved")
        return {"ok": True}

    @app.post("/api/play")
    async def play(song: Title):
        message, found = app.state.station.request(song.title)
        if not found:
            raise HTTPException(404, message)
        return {"message": message}

    @app.post("/api/queue")
    async def queue(song: QueueUp):
        title = app.state.station.queue_up(song.title, song.first, by=FRIEND.get())
        if title is None:
            raise HTTPException(409, "that one is on already, or gone")
        return {"title": title}

    @app.post("/api/order")
    async def order(want: Order):
        app.state.station.reorder(want.ids)
        return {"ok": True}

    @app.post("/api/queue/clear")
    async def clear_queue():
        return {"removed": app.state.station.clear_queue()}

    @app.post("/api/alike")
    async def alike(song: Title):
        result = app.state.station.alike(song.title)
        if result is None:
            raise HTTPException(404, "that song is gone")
        return result

    @app.post("/api/rename")
    async def rename(want: Rename):
        title = app.state.station.rename(want.title, want.new)
        if title is None:
            raise HTTPException(409, "there is another song by that name already")
        return {"title": title}

    @app.get("/api/download")
    async def download(title: Annotated[str, Query(max_length=200)]):
        """A song to keep, as an MP3 that plays anywhere."""
        path = app.state.station.file_of(title)
        if path is None or not path.exists():
            raise HTTPException(404, "that song is gone")
        name = file_name(title)
        sound = await asyncio.to_thread(as_mp3, path)
        plain = name.encode("ascii", "replace").decode().replace("?", "_")  # for whatever can't read the other
        return Response(sound, media_type="audio/mpeg", headers={"Content-Disposition": f"attachment; filename=\"{plain}.mp3\"; filename*=UTF-8''{quote(name, safe='')}.mp3"})

    @app.post("/api/calibrate")
    async def calibrate(want: Calibrate):
        app.state.station.set_two_takes(want.two_takes)
        return {"ok": True}

    @app.post("/api/hosts")
    async def set_hosts(want: Hosts):
        app.state.station.set_hosts(want.names, want.styles)
        return {"ok": True}

    @app.post("/api/live")
    async def go_live(want: GoLive):
        """Let others listen through a link, or stop that."""
        try:
            if want.kind:
                app.state.broadcast.set_kind(want.kind)
            if (want.listed, want.name, want.about) != (None, None, None):
                app.state.broadcast.set_listing(want.listed, want.name, want.about)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        if want.share is not None:
            app.state.broadcast.set_share(want.share)
        if want.on is not None:
            await (app.state.broadcast.go_live() if want.on else app.state.broadcast.stop())
        if want.on and app.state.broadcast.trouble:
            raise HTTPException(503, app.state.broadcast.trouble)
        return {"ok": True}

    @app.post("/api/requests/accept")
    async def accept(which: OneOrAll):
        result = app.state.broadcast.accept(which.id)
        if result is None:
            raise HTTPException(404, "nobody is asking for that any more")
        return result

    @app.post("/api/requests/dismiss")
    async def dismiss(which: OneOrAll):
        if not app.state.broadcast.dismiss(which.id):
            raise HTTPException(404, "that one is gone already")
        return {"ok": True}

    @app.post("/api/requests/auto")
    async def auto(want: Switch):
        app.state.broadcast.set_auto(want.on)
        return {"ok": True}

    @app.get("/audio/{audio_id}")
    async def audio(audio_id: str):
        path = app.state.station.audio_file(audio_id)
        if path is None or not path.exists():
            raise HTTPException(404, "that's gone")
        return FileResponse(path)

    @app.get("/assets/voice/{voice}")
    async def voice_sample(voice: str):
        path = ASSETS / "voices" / "live" / f"{voice}.mp3"
        if not any(voice in t.voices.values() for tones in cast.TONES.values() for t in tones.values()) or not path.exists():
            raise HTTPException(404, "no sample of that one")
        return FileResponse(path)

    @app.websocket("/ws")
    async def live(ws: WebSocket):
        if not from_here(ws.headers.get("origin")):
            await ws.close(1008)
            return
        await ws.accept()
        radio = app.state.station
        events = radio.subscribe()

        async def send():
            await ws.send_json(snapshot())
            while True:
                event = await events.get()
                await ws.send_json(event)
                if events.empty() and event["kind"] not in ("speech", "caption"):
                    if not radio.is_listening(events):
                        return  # fell too far behind: the page will reconnect
                    await ws.send_json(snapshot())  # keep the numbers on the page fresh

        async def until_closed():
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass

        tasks = [asyncio.create_task(send()), asyncio.create_task(until_closed())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            for result in await asyncio.gather(*tasks, return_exceptions=True):
                if isinstance(result, Exception) and not isinstance(result, (WebSocketDisconnect, RuntimeError)):
                    raise result
            radio.unsubscribe(events)

    app.include_router(blind.routes())
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app
