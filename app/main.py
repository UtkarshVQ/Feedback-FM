"""The web server: the player page, its live updates, and what the listener sends.

Only this computer can reach it. Start it with scripts/start.py.
"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .ears import MAX_S, RATE, Ears
from .station import Station

WEB = Path(__file__).resolve().parent.parent / "web"
LOCAL = {"127.0.0.1", "localhost"}


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class Song(BaseModel):
    track_id: str


class Title(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class Seek(BaseModel):
    track_id: str
    position: float = Field(ge=0, allow_inf_nan=False)


class Between(BaseModel):
    transition: Literal["crossfade", "blend"]


class Hosts(BaseModel):
    names: list[Literal["rakim", "luna"]] = Field(min_length=1)
    styles: dict[Literal["rakim", "luna"], Literal["dry", "lively"]] = {}


class Rating(BaseModel):
    track_id: str
    choice: Literal["a", "b"]


def from_here(origin: str | None) -> bool:
    """Browsers send where a request came from. Other websites must not control the radio."""
    return origin is None or urlparse(origin).hostname in LOCAL


def create_app(station: Station | None = None, ears: Ears | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.station = station or Station(config.load_providers())
        app.state.ears = ears or Ears()
        await app.state.station.start()
        yield
        await app.state.station.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*LOCAL, "testserver"])

    @app.middleware("http")
    async def same_site_only(request: Request, call_next):
        if not from_here(request.headers.get("origin")):
            return JSONResponse({"detail": "not allowed"}, 403)
        return await call_next(request)

    @app.get("/api/state")
    async def state():
        return app.state.station.snapshot()

    @app.post("/api/say")
    async def say(message: Message):
        return await app.state.station.say(message.text)

    @app.post("/api/rate")
    async def rate(rating: Rating):
        if not app.state.station.rate(rating.track_id, rating.choice):
            raise HTTPException(404, "that song has already played")
        return {"ok": True}

    @app.post("/api/listen")
    async def listen(request: Request):
        """What the listener said, as raw 16kHz 16-bit sound."""
        sound = bytearray()
        async for piece in request.stream():
            sound += piece
            if len(sound) > MAX_S * RATE * 2 + 4096:
                raise HTTPException(413, "that was a long one: keep it under 30 seconds")
        try:
            text = await app.state.ears.hear(bytes(sound))
        except Exception as e:
            raise HTTPException(503, "I can't hear you right now: type it instead") from e
        if not text:
            raise HTTPException(422, "I didn't catch that")
        return await app.state.station.say(text[:500])

    @app.post("/api/hush")
    async def hush():
        app.state.station.hush()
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

    @app.post("/api/transition")
    async def transition(want: Between):
        app.state.station.set_transition(want.transition)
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

    @app.post("/api/hosts")
    async def set_hosts(want: Hosts):
        app.state.station.set_hosts(want.names, want.styles)
        return {"ok": True}

    @app.get("/audio/{audio_id}")
    async def audio(audio_id: str):
        path = app.state.station.audio_file(audio_id)
        if path is None or not path.exists():
            raise HTTPException(404, "that's gone")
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
            await ws.send_json(radio.snapshot())
            while True:
                await ws.send_json(await events.get())
                if events.empty():
                    if not radio.is_listening(events):
                        return  # fell too far behind: the page will reconnect
                    await ws.send_json(radio.snapshot())  # keep the numbers on the page fresh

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

    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app
