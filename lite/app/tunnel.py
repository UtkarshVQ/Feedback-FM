"""A public address for the listeners' page, through a free Cloudflare quick tunnel. No account, and nothing to open in the router.

cloudflared is Cloudflare's own program. This version is downloaded the first time somebody goes live, and only used if it is
exactly the file that was published.
"""

import asyncio
import hashlib
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.request
from collections.abc import Callable

from .places import MODELS

VERSION, SHA256 = "2026.12.2", "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"
SOURCE = f"https://github.com/cloudflare/cloudflared/releases/download/{VERSION}/cloudflared-windows-amd64.exe"
PROGRAM = MODELS / f"cloudflared-{VERSION}.exe"
ADDRESS = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
PATIENCE_S, NAMED_S = 45, 90  # for a connection, and for its name to be known everywhere
NAME_SERVERS = ("kevin.ns.cloudflare.com", "marjory.ns.cloudflare.com")


class NoTunnel(Exception):
    """Why there is no public address, in words for the owner."""


def _program() -> str:
    if os.name != "nt":
        if found := shutil.which("cloudflared"):
            return found
        raise NoTunnel("Install cloudflared first: it's free, from Cloudflare")
    if not PROGRAM.exists():
        PROGRAM.parent.mkdir(parents=True, exist_ok=True)
        part = PROGRAM.with_suffix(".part")
        try:
            urllib.request.urlretrieve(SOURCE, part)
        except OSError as e:
            raise NoTunnel("Couldn't download the connection program. Is the internet working?") from e
        if hashlib.sha256(part.read_bytes()).hexdigest() != SHA256:
            part.unlink()
            raise NoTunnel("The connection program that was downloaded isn't the right file, so it was thrown away")
        part.replace(PROGRAM)
    return str(PROGRAM)


def _exists(name: str) -> bool:
    """Whether Cloudflare's own name servers know this name yet."""
    question = b"".join(bytes([len(part)]) + part.encode() for part in name.split(".")) + b"\0" + struct.pack(">HH", 1, 1)
    for server in NAME_SERVERS:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(2)
                number = os.urandom(2)
                s.sendto(number + struct.pack(">HHHHH", 0, 1, 0, 0, 0) + question, (socket.gethostbyname(server), 53))
                answer = s.recv(1024)
        except OSError:
            return False
        if answer[:2] != number or answer[3] & 15 or not int.from_bytes(answer[6:8], "big"):
            return False
    return True


class Tunnel:
    def __init__(self):
        self._process: subprocess.Popen | None = None

    async def open(self, port: int, lost: Callable[[], None]) -> str:
        """The address others can use. `lost` is called if it stops working later on."""
        program, loop, ready = await asyncio.to_thread(_program), asyncio.get_running_loop(), asyncio.Event()
        no_settings = PROGRAM.parent / "cloudflared.yml"  # its own settings file, if there is one, would get in the way
        no_settings.parent.mkdir(parents=True, exist_ok=True)
        no_settings.touch()
        env = {k: v for k, v in os.environ.items() if not re.search(r"(?i)key|token|secret|^TUNNEL", k)}  # none of its business
        process = self._process = subprocess.Popen([program, "tunnel", "--no-autoupdate", "--config", str(no_settings), "--url", f"http://127.0.0.1:{port}"],
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env, text=True, encoding="utf-8", errors="replace")
        found: dict[str, str] = {}

        def tell(what: Callable[[], None]) -> None:
            try:
                loop.call_soon_threadsafe(what)
            except RuntimeError:
                pass  # the radio has been switched off

        def read() -> None:
            for line in process.stderr:
                if "address" not in found and (m := ADDRESS.search(line)):
                    found["address"] = m[0]
                if "address" in found and "Registered tunnel connection" in line:
                    found["up"] = "yes"
                    tell(ready.set)
            tell(ready.set)
            if self._process is process and "up" in found:
                tell(lost)

        threading.Thread(target=read, daemon=True).start()
        try:
            await asyncio.wait_for(ready.wait(), PATIENCE_S)
        except TimeoutError:
            pass
        except BaseException:
            await self.close()
            raise
        if "up" not in found:
            await self.close()
            raise NoTunnel("Cloudflare didn't give us an address. Try again in a minute")
        await self._known(found["address"])
        return found["address"]

    async def _known(self, address: str) -> None:
        """Wait until the new name can be looked up. Anybody who tries it sooner is told it doesn't exist, and whoever they asked
        remembers that for a minute. So ask the one place that doesn't: the servers the name comes from."""
        name, until = address.removeprefix("https://"), time.monotonic() + NAMED_S
        while time.monotonic() < until:
            if await asyncio.to_thread(_exists, name):
                await asyncio.sleep(2)  # there are several of them, and they don't all know at once
                return
            await asyncio.sleep(1)

    async def close(self) -> None:
        process, self._process = self._process, None
        if process and process.poll() is None:
            process.terminate()
            await asyncio.to_thread(process.wait, 10)
