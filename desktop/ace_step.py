"""Installs ACE-Step, the music model's own software, into a folder and a Python of its own: nothing else on the computer changes."""

import os
import re
import shutil
import subprocess
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx

from app import product
from app.downloads import Stopped, Trouble
from app.places import DATA, HOME

from .windows import ends_with_us

COMMIT = "2e59c9d00d62c86ddb3d3b779203a20663f001f7"  # the ACE-Step this was made and tested with
SOURCE = f"https://github.com/ace-step/ACE-Step-1.5/archive/{COMMIT}.zip"
TOOLS = HOME / "tools"


class AceStep:
    FILES = [{"path": "tools/uv.zip", "url": "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip", "size": 15809813,
              "sha256": "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f", "unpack": ["uv.exe"]}]

    def __init__(self, stop: threading.Event, say: Callable[[str], None]):
        self.stop, self.say, self._process = stop, say, None

    def done(self) -> bool:
        return (product.ace_step() / ".ready").exists()

    def halt(self) -> None:
        if self._process:
            self._process.kill()

    def install(self) -> None:
        home = product.ace_step()
        if not (home / ".unpacked").exists():
            self.say("Unpacking the music software")
            self._unpack(home)
        self.say("Installing the music software. This is the last part, and takes a few minutes")
        cache = TOOLS / "cache"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("UV_", "PYTHON", "VIRTUAL_ENV", "_PYI", "GEMINI"))}
        env |= {"UV_CACHE_DIR": str(cache), "UV_PYTHON_INSTALL_DIR": str(TOOLS / "python"), "UV_PYTHON_PREFERENCE": "only-managed", "UV_NO_CONFIG": "1", "UV_LINK_MODE": "hardlink", "UV_HTTP_TIMEOUT": "120"}
        said, coming = [], {}
        self._process = subprocess.Popen([str(TOOLS / "uv.exe"), "sync", "--frozen", "--no-dev", "--python", "3.12", "--project", str(home)], cwd=home, env=env, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=product.QUIET)
        ends_with_us(self._process)
        for line in self._process.stderr:
            said = [*said, line.strip()][-20:]
            if m := re.search(r"Downloading (\S+) \(([\d.]+)\s*([KMG])iB\)", line):
                coming[m[1]] = float(m[2]) * {"K": .001, "M": 1, "G": 1024}[m[3]]
            elif m := re.search(r"Downloaded (\S+)", line):
                coming.pop(m[1], None)
            if coming:
                biggest = max(coming, key=coming.get)
                self.say(f"Installing the music software: {biggest}, {coming[biggest] / 1024:.1f}GB" if coming[biggest] > 500 else f"Installing the music software: {biggest}")
            elif len(said) > 1:
                self.say("Installing the music software. Nearly there")
        failed, self._process = self._process.wait(), None
        if self.stop.is_set():
            raise Stopped
        if failed:
            DATA.mkdir(parents=True, exist_ok=True)
            (DATA / "setup.log").write_text("\n".join(said), encoding="utf-8")
            raise Trouble("The music software couldn't be installed. Check the internet connection and the free disk space, then try again. The details are in data\\setup.log")
        shutil.rmtree(cache, ignore_errors=True)  # its files live on where they were installed
        (home / ".ready").touch()

    def _unpack(self, home: Path) -> None:
        """GitHub makes this file when it's asked for, so it has no fixed size or fingerprint. The commit in its address says exactly what is in it."""
        zipped = TOOLS / "ace-step.zip"
        TOOLS.mkdir(parents=True, exist_ok=True)
        try:
            with httpx.stream("GET", SOURCE, follow_redirects=True, timeout=60) as r, open(zipped, "wb") as f:
                r.raise_for_status()
                for piece in r.iter_bytes():
                    f.write(piece)
                    if self.stop.is_set():
                        raise Stopped
        except httpx.HTTPError as e:
            raise Trouble("Couldn't fetch the music software. Is the internet working?") from e
        with zipfile.ZipFile(zipped) as z:
            for info in z.infolist():
                name = info.filename.partition("/")[2]  # everything is in one folder, named after the commit
                to = (home / name).resolve()
                if not name or info.is_dir() or home.resolve() not in to.parents:
                    continue
                to.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as a, open(to, "wb") as b:
                    shutil.copyfileobj(a, b)
        zipped.unlink()
        (home / ".unpacked").touch()
