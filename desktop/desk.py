"""The app's own first page and what it can do: set up, start and stop the radio, and join somebody else's. Only the app's window can use it."""

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import directory, product
from app.launch import in_use
from app.places import DATA, HOME, ROOT, WEB

from . import settings
from .bot import TOKEN_PAGE, DiscordBot, NotAToken
from .links import station
from .setup import Setup
from .windows import Bell, ends_with_us, graphics_card

PAGES = Path(__file__).resolve().parent / "web"
KEY_PAGE = "https://aistudio.google.com/apikey"
ASK_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
OPENS = {"key": KEY_PAGE, "bots": TOKEN_PAGE, "terms": "https://ai.google.dev/gemini-api/terms", "licences": str(ROOT / "THIRD-PARTY.txt"), "folder": str(HOME), "saved": str(DATA / "saved")}
PATIENCE_S = 60
TUNER = "/shared/tuner.html"


def free_port(wanted: int) -> int:
    """The usual one if it can be had: the page remembers its volume and look by it."""
    return next(p for p in range(wanted, wanted + 1000, 10) if not in_use(p))


class Radio:
    """The station, running as a program of its own."""

    def __init__(self):
        self.state, self.trouble, self.url, self.mock = "off", "", "", False  # off, starting or on
        self._process: subprocess.Popen | None = None
        self._bell: Bell | None = None
        self._turn = threading.Lock()

    def start(self, desk: str, mock: bool) -> None:
        with self._turn:
            if self.state != "off":
                return
            self.state, self.trouble, self.mock = "starting", "", mock
            port, music = free_port(product.APP_PORTS["radio"]), free_port(product.APP_PORTS["music"])
            self.url, self._bell = f"http://127.0.0.1:{port}", Bell()
            us = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "desktop"]
            env = {k: v for k, v in os.environ.items() if k not in settings.CHOICES} | {"FEEDBACK_DESK": desk, "FEEDBACK_HOME": str(HOME)}
            self._process = subprocess.Popen([*us, "--radio", str(port), str(music), self._bell.name, str(os.getpid()), *(["--mock"] if mock else [])], cwd=ROOT, env=env, creationflags=product.QUIET)
            ends_with_us(self._process)
            threading.Thread(target=self._watch, args=(self._process, self.url), daemon=True).start()

    def _watch(self, process: subprocess.Popen, url: str) -> None:
        until = time.monotonic() + PATIENCE_S
        while process.poll() is None and self.state == "starting" and self._process is process:
            try:
                httpx.get(url, timeout=2).raise_for_status()
                self.state = "on"
            except httpx.HTTPError:
                if time.monotonic() > until:
                    process.kill()
                time.sleep(.3)
        process.wait()
        if self._process is process:  # nobody asked it to stop
            self._process, self.state = None, "off"
            self.trouble = "The station stopped by itself. Start it again, and if it keeps happening, look in data\\radio.log."

    def stop(self) -> None:
        with self._turn:
            process, self._process = self._process, None
            if process:
                self._bell.ring()
                try:
                    process.wait(12)
                except subprocess.TimeoutExpired:
                    process.kill()
            self.state = "off"

    def ask(self, method: str, path: str) -> dict:
        try:
            return httpx.request(method, self.url + path, json={} if method == "POST" else None, timeout=3).json()
        except (httpx.HTTPError, ValueError):
            return {}

    def audience(self) -> int:
        """How many people are listening along right now."""
        live = self.ask("GET", "/api/state").get("broadcast") or {} if self.state == "on" else {}
        return live.get("listeners", 0) if live.get("state") == "live" else 0


class Key(BaseModel):
    key: str = Field(max_length=200)


class Link(BaseModel):
    link: str = Field(max_length=300)


class Token(BaseModel):
    token: str = Field(max_length=300)


class Choice(BaseModel):
    name: Literal["LIVE", "ENGINE_SPEED"]
    value: Literal["", "off", "careful", "quick"]


class Start(BaseModel):
    mock: bool = False


class Wish(BaseModel):
    wish: str = Field(min_length=1, max_length=200)


class Reported(BaseModel):
    id: str = Field(pattern=r"^[a-f0-9]{16,64}$")


class What(BaseModel):
    what: Literal["key", "bots", "invitation", "terms", "licences", "folder", "saved"]


def page() -> str:
    """The first page, with the logo and icon of the radio's own."""
    radio, home = (WEB / "index.html").read_text(encoding="utf-8"), (PAGES / "home.html").read_text(encoding="utf-8")
    between = lambda a, b: radio[radio.index(a): radio.index(b, radio.index(a)) + len(b)]  # noqa: E731
    return home.replace("<!--logo-->", between("<h1", "</h1>")).replace("<!--icon-->", between('<link rel="icon"', "</svg>\">"))


def make_desk(port: int, setup: Setup, radio: Radio, window, bot: DiscordBot | None = None) -> FastAPI:
    """`window` can come forward, show an address and ask for a folder."""
    app, here = FastAPI(docs_url=None, redoc_url=None, openapi_url=None), f"http://127.0.0.1:{port}"
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    card, bot = graphics_card(), bot or DiscordBot(DATA)

    def own_station() -> str:
        """The link for Discord, while the station in this app is live."""
        live = radio.ask("GET", "/api/state").get("broadcast") or {} if radio.state == "on" else {}
        return live.get("remote", "")

    @app.middleware("http")
    async def only_us(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method != "GET" and origin is not None and origin != here:
            return JSONResponse({"detail": "that came from another website"}, 403)
        answer = await call_next(request)
        answer.headers["Cache-Control"] = "no-cache"
        stations = "; connect-src 'self' https://*.trycloudflare.com wss://*.trycloudflare.com; media-src 'self' blob:" if request.url.path == TUNER else ""  # the only page here that talks to others
        rooms = f"'self' {radio.url}".strip() if request.url.path == "/" else "'none'"  # the first page opens over a station that plays on, but only over our own
        answer.headers["Content-Security-Policy"] = f"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors {rooms}{stations}"
        return answer

    @app.get("/")
    def home():
        return HTMLResponse(page())

    @app.get("/api/status")
    def status():
        room = shutil.disk_usage(HOME).free / 1e9
        return {"name": product.NAME, "version": product.VERSION, "card": {"name": card[0], "gb": round(card[1] / 1024), "good": card[1] >= product.CARD_MB} if card else None,
                "wants": product.CARD_WORDS, "smaller": product.SMALLER, "room": round(room), "needs_room": product.DISK_GB, "key": bool(settings.read("GEMINI_API_KEY")),
                "live": settings.read("LIVE") != "off", "speed": settings.read("ENGINE_SPEED"), "speeds": product.MUSIC == "engine", "setup": setup.public(),
                "radio": {"state": radio.state, "trouble": radio.trouble, "url": radio.url, "mock": radio.mock}, "discord": bot.state, "settles": product.SETTLES}

    @app.post("/api/key")
    def key(want: Key):
        text = want.key.strip()
        if not text:
            settings.write("GEMINI_API_KEY", "")
            return {"ok": True}
        if not text.isascii() or len(text) < 20 or any(c.isspace() for c in text):
            raise HTTPException(422, "That doesn't look like a key. Copy the whole of it, and nothing else.")
        try:
            answer = httpx.get(ASK_GEMINI, headers={"x-goog-api-key": text}, timeout=15)
        except httpx.HTTPError as e:
            raise HTTPException(503, "Google can't be reached to check it. Is the internet working?") from e
        if answer.status_code in (400, 401, 403):
            raise HTTPException(422, "Google doesn't accept this key. Copy it again, or make a new one.")
        try:
            settings.write("GEMINI_API_KEY", text)
        except ValueError as e:
            raise HTTPException(422, "That doesn't look like a key. Copy the whole of it, and nothing else.") from e
        return {"ok": True}

    @app.post("/api/choice")
    def choice(want: Choice):
        settings.write(want.name, want.value)
        return {"ok": True}

    @app.post("/api/setup")
    def begin():
        setup.start()
        return {"ok": True}

    @app.post("/api/setup/pause")
    def wait():
        setup.pause()
        return {"ok": True}

    @app.post("/api/bring")
    def bring():
        """From a copy of the project: its models, and the listener's songs and settings."""
        folder = window.folder()
        if not folder:
            return {"words": ""}
        other = Path(folder)
        if not (other / "app" / "station.py").exists():
            raise HTTPException(422, "That isn't a folder with the radio in it.")
        if radio.state != "off":
            raise HTTPException(409, "Stop the station first.")
        songs = 0
        for thing in (other / "data").glob("*"):
            to = DATA / thing.name
            if thing.name == "saved" and thing.is_dir():
                for f in (f for f in thing.rglob("*") if f.is_file()):
                    mine = to / f.relative_to(thing)
                    if not mine.exists():
                        mine.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(f, mine)
                        songs += f.suffix in (".mp3", ".ogg", ".flac", ".wav")
            elif thing.suffix == ".json" and not to.exists():
                DATA.mkdir(parents=True, exist_ok=True)
                shutil.copy2(thing, to)
        if not settings.read("GEMINI_API_KEY") and (other / ".env").exists():
            for line in (other / ".env").read_text(encoding="utf-8-sig").splitlines():
                if line.startswith("GEMINI_API_KEY="):
                    settings.write("GEMINI_API_KEY", line.partition("=")[2].split(" #")[0].strip().strip("\"'"))
        files = setup.files.bring(other)
        return {"words": f"Brought over {songs} sound files and {files} model files."}

    @app.post("/api/start")
    def start(want: Start):
        radio.start(here, want.mock)
        return {"ok": True}

    @app.post("/api/stop")
    def stop():
        radio.stop()
        return {"ok": True}

    @app.get("/api/discord")
    def discord():
        return {**bot.public(), "live": bool(own_station()), "radio": radio.state}

    @app.get("/api/discord/station")
    def for_the_bot():
        return {"link": own_station()}

    @app.post("/api/discord/token")
    def token(want: Token):
        """Check it, keep it and start the bot."""
        try:
            bot.keep(want.token)
        except NotAToken as e:
            raise HTTPException(422, str(e)) from e
        bot.stop()
        bot.start(here)
        return {"ok": True}

    @app.post("/api/discord/forget")
    def forget():
        bot.stop()
        bot.forget()
        return {"ok": True}

    @app.post("/api/discord/start")
    def start_bot():
        bot.start(here)
        return {"ok": True}

    @app.post("/api/discord/stop")
    def stop_bot():
        bot.stop()
        return {"ok": True}

    @app.post("/api/join")
    def join(want: Link):
        address = station(want.link)
        if not address:
            raise HTTPException(422, "That isn't a link to a station. It looks like https://some-words.trycloudflare.com")
        try:
            there = httpx.get(address, timeout=12)
            found = there.status_code == 200 and "<title>Feedback FM" in there.text[:4000]
        except httpx.HTTPError:
            found = False
        if not found:
            raise HTTPException(404, "That station isn't on the air any more, or the internet isn't working. A link stops working when its owner stops.")
        unheard()
        return {"url": f"{address}/#app"}

    def unheard() -> None:
        if radio.state == "on" and not radio.audience():
            radio.ask("POST", "/api/pause")  # one at a time

    async def listed() -> list[dict]:
        try:
            return await directory.stations()
        except directory.NoList as e:
            raise HTTPException(503, str(e)) from e

    @app.get("/api/explore")
    async def explore():
        """The public stations, for the page to tune through."""
        return {"stations": await listed(), "ai": bool(settings.read("GEMINI_API_KEY"))}

    @app.post("/api/explore/quiet")
    def quiet():
        unheard()
        return {"ok": True}

    @app.post("/api/explore/find")
    async def find(want: Wish):
        """Stations for a wish in anybody's own words, with their own key."""
        from app.providers.base import ProviderError
        from app.providers.gemini import Gemini
        key, stations = settings.read("GEMINI_API_KEY"), (await listed())[:100]
        if not key:
            raise HTTPException(409, "That takes a Gemini key")
        if not stations:
            return {"ids": []}
        gemini = Gemini(key)
        try:
            found = await gemini.find_stations(want.wish, [{k: s.get(k) for k in ("name", "about", "genres", "moods", "title", "singing")} for s in stations])
        except ProviderError as e:
            raise HTTPException(503, "Gemini can't look right now") from e
        finally:
            await gemini.close()
        return {"ids": [stations[n]["id"] for n in found]}

    @app.post("/api/explore/report")
    async def report(want: Reported):
        try:
            await directory.report(want.id)
        except directory.NoList as e:
            raise HTTPException(503, str(e)) from e
        return {"ok": True}

    @app.post("/api/open")
    def open_link(want: Link):
        """From a second copy of the app, started by a link or the icon."""
        window.forward()
        if address := station(want.link):
            window.show(f"{here}/#join={urlparse(address).hostname}")
        return {"ok": True}

    @app.post("/api/look")
    def look(want: What):
        path = bot.invitation if want.what == "invitation" else OPENS[want.what]
        if not path:
            raise HTTPException(409, "The bot has to be on first.")
        if want.what == "saved":
            Path(path).mkdir(parents=True, exist_ok=True)
        os.startfile(path)
        return {"ok": True}

    app.mount("/shared", StaticFiles(directory=WEB), name="shared")
    app.mount("/", StaticFiles(directory=PAGES), name="pages")
    return app
