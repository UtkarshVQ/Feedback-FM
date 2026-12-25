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
from .station import Station

WEB = Path(__file__).resolve().parent.parent / "web"
LOCAL = {"127.0.0.1", "localhost"}


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class Rating(BaseModel):
    track_id: str
    choice: Literal["a", "b"]


def from_here(origin: str | None) -> bool:
    """Browsers send where a request came from. Other websites must not control the radio."""
    return origin is None or urlparse(origin).hostname in LOCAL


def create_app(station: Station | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.station = station or Station(config.load_providers())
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

    @app.get("/audio/{track_id}")
    async def audio(track_id: str):
        track = app.state.station.tracks().get(track_id)
        if track is None or not track.path.exists():
            raise HTTPException(404, "that song is gone")
        return FileResponse(track.path)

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
