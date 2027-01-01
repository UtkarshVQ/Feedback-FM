"""The Discord bot (discord-bot/) as a part of the app: a program of its own, like the radio, that starts and stops from the first page."""

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

from app import product
from app.places import DATA, HOME, ROOT

from .windows import Bell, ends_with_us, when_told

TOKEN_PAGE = "https://discord.com/developers/applications"
WHO_AM_I = "https://discord.com/api/v10/users/@me"
INVITATION = "https://discord.com/oauth2/authorize?"
REFUSED = "Discord doesn't accept this token any more. Make a new one on the Bot page with Reset Token, and paste it here."


class NotAToken(Exception):
    """Why not, in words for whoever pasted it."""


class DiscordBot:
    def __init__(self, data: Path = DATA):
        self.state, self.trouble = "off", ""  # off, starting or on
        self._token, self._news, self._log = data / "discord.token", data / "discord.status", data / "discord.log"
        self._process: subprocess.Popen | None = None
        self._bell: Bell | None = None
        self._turn = threading.Lock()

    @property
    def has_token(self) -> bool:
        return self._token.exists()

    def keep(self, token: str) -> None:
        """Only one that works is kept, in a file of its own: the radio has no use for it."""
        token = token.strip().strip("\"'")
        if not re.fullmatch(r"[\w-]{20,}\.[\w-]{4,}\.[\w-]{20,}", token, re.ASCII):
            raise NotAToken("That doesn't look like a token. It is long and has two dots in it. It comes from the Bot page, under Reset Token, not from General Information.")
        try:
            answer = httpx.get(WHO_AM_I, headers={"Authorization": f"Bot {token}"}, timeout=15)
        except httpx.HTTPError as e:
            raise NotAToken("Discord can't be reached to check it. Is the internet working?") from e
        if answer.status_code in (401, 403):
            raise NotAToken("Discord doesn't accept this token. Press Reset Token again and copy the whole of the new one.")
        if answer.status_code != 200:
            raise NotAToken("Discord is having trouble. Try again in a minute.")
        self._token.parent.mkdir(parents=True, exist_ok=True)
        part = self._token.with_suffix(".part")
        part.write_text(token, encoding="utf-8")
        os.replace(part, self._token)

    def forget(self) -> None:
        self._token.unlink(missing_ok=True)
        self.trouble = ""

    def _about(self) -> dict:
        try:
            about = json.loads(self._news.read_text(encoding="utf-8"))
            return about if isinstance(about, dict) else {}
        except (OSError, ValueError):
            return {}

    @property
    def invitation(self) -> str:
        link = self._about().get("link", "") if self.state == "on" else ""
        return link if link.startswith(INVITATION) else ""

    def public(self) -> dict:
        about = self._about() if self.state == "on" else {}
        return {"token": self.has_token, "state": self.state, "trouble": self.trouble, "name": about.get("name", ""), "link": self.invitation, "servers": about.get("servers", []), "playing": about.get("playing", [])}

    def start(self, desk: str) -> None:
        with self._turn:
            if self.state != "off" or not self.has_token:
                return
            self.state, self.trouble, self._bell = "starting", "", Bell()
            self._news.unlink(missing_ok=True)
            us = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "desktop"]
            self._process = subprocess.Popen([*us, "--bot", self._bell.name, str(os.getpid()), desk, str(self._token), str(self._news)], cwd=ROOT, env={**os.environ, "FEEDBACK_HOME": str(HOME)}, creationflags=product.QUIET)
            ends_with_us(self._process)
            threading.Thread(target=self._watch, args=(self._process,), daemon=True).start()

    def _watch(self, process: subprocess.Popen) -> None:
        while process.poll() is None and self._process is process:
            if self.state == "starting" and self._about().get("link"):
                self.state = "on"
            time.sleep(.3)
        process.wait()
        if self._process is process:  # nobody asked it to stop
            self.trouble = self._about().get("trouble") or f"The bot stopped by itself. Switch it on again, and if it keeps happening, look in {self._log}."
            self._process, self.state = None, "off"

    def stop(self) -> None:
        with self._turn:
            process, self._process = self._process, None
            if process:
                self._bell.ring()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    process.kill()
            self.state = "off"


def run(args: list[str]) -> None:
    """The bot itself, in its own program, until the bell rings or the app is gone."""
    bell, parent, desk, token, news = args[0], int(args[1]), args[2], Path(args[3]), Path(args[4])

    def tell(about: dict) -> None:
        part = news.with_suffix(".part")
        try:
            part.write_text(json.dumps(about), encoding="utf-8")
            os.replace(part, news)
        except OSError as e:  # somebody is just reading it. The next news isn't far
            print(f"Couldn't tell the app: {e}")

    stop = threading.Event()
    when_told(bell, parent, stop)
    sys.path.insert(0, str(ROOT / "discord-bot"))
    import logging

    import discord
    from bot.client import Bot
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(message)s", datefmt="%H:%M")
    logging.getLogger("feedback").setLevel(logging.INFO)

    async def own() -> str:
        async with httpx.AsyncClient(timeout=5) as http:
            try:
                return (await http.get(f"{desk}/api/discord/station")).json()["link"]
            except (httpx.HTTPError, ValueError, KeyError):
                return ""

    async def be() -> None:
        bot = Bot(own, tell)
        life, told = asyncio.create_task(bot.start(token.read_text(encoding="utf-8").strip())), asyncio.create_task(asyncio.to_thread(stop.wait))
        try:
            await asyncio.wait({life, told}, return_when=asyncio.FIRST_COMPLETED)
            if life.done():
                life.result()
        finally:
            await bot.close()
            stop.set()

    try:
        asyncio.run(be())
    except discord.LoginFailure:
        tell({"trouble": REFUSED})
    except (OSError, discord.DiscordException) as e:
        print(f"{type(e).__name__}: {e}")
        tell({"trouble": "Discord can't be reached. Is the internet working?"})
