"""Fetches the models: every file is pinned in assets/downloads.json, carries on where it stopped, and is checked before it's used."""

import hashlib
import json
import os
import shutil
import threading
import time
import zipfile
from pathlib import Path

import httpx

from .places import ASSETS, HOME

TRIES, PIECE = 6, 1 << 20


class Stopped(Exception):
    """They pressed pause."""


class Trouble(Exception):
    """Why it didn't work, in words for the listener."""


def pinned() -> list[dict]:
    return [f for group in json.loads((ASSETS / "downloads.json").read_text(encoding="utf-8")).values() for f in group]


def fingerprint(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _here(file: dict, home: Path) -> bool:
    path = home / file["path"]
    if inside := file.get("unpack"):
        return all((path.parent / Path(name).name).exists() for name in inside)
    return path.exists() and (path.stat().st_size == file["size"] or path.suffix == ".py")  # ACE-Step brings its own code up to date


class Downloads:
    def __init__(self, files: list[dict] | None = None, home: Path = HOME):
        self.files, self.home = pinned() if files is None else files, home
        self.stop = threading.Event()
        self.now = ""       # what is being fetched
        self._got = 0       # of that one
        self._pace: list[tuple[float, int]] = []

    def missing(self) -> list[dict]:
        return [f for f in self.files if not _here(f, self.home)]

    @property
    def total(self) -> int:
        return sum(f["size"] for f in self.files)

    def progress(self) -> dict:
        """How far it is, and how long the rest should take."""
        left = self.missing()
        done = self.total - sum(f["size"] for f in left) + (self._got if self.now else 0)
        rate = 0.
        if len(self._pace) > 1:
            (t0, b0), (t1, b1) = self._pace[0], self._pace[-1]
            rate = (b1 - b0) / max(.1, t1 - t0)
        return {"done": min(done, self.total), "total": self.total, "now": self.now, "rate": rate, "left_s": round((self.total - done) / rate) if rate > 1000 else None}

    def run(self) -> None:
        self.stop.clear()
        self._pace.clear()
        try:
            for file in self.missing():
                self._fetch(file)
        finally:
            self.now = ""

    def _fetch(self, file: dict) -> None:
        path = self.home / file["path"]
        part = path.with_name(path.name + ".part")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.now, self._got = path.name, part.stat().st_size if part.exists() else 0
        wrong = 0
        for again in range(TRIES):
            try:
                if self._got < file["size"]:
                    self._stream(file, part)
                if fingerprint(part) == file["sha256"]:
                    break
                part.unlink()
                self._got, wrong = 0, wrong + 1
                if wrong > 1:
                    raise Trouble(f"{path.name} isn't the file this app was made with, so it was thrown away. Try again later")
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (401, 403, 404, 410):
                    raise Trouble(f"{path.name} isn't where it used to be. There may be a newer version of this app") from e
                self._wait(again)
            except httpx.HTTPError:
                self._wait(again)
            except OSError as e:
                raise Trouble("The disk is full" if getattr(e, "winerror", 0) == 112 or e.errno == 28 else f"Couldn't save {path.name}: {e.strerror or e}") from e
        else:
            raise Trouble("The internet connection keeps dropping. What's here so far is kept, so try again when it's back")
        if inside := file.get("unpack"):
            with zipfile.ZipFile(part) as z:
                for name in inside:
                    out = path.parent / (Path(name).name + ".part")
                    with z.open(name) as a, open(out, "wb") as b:
                        shutil.copyfileobj(a, b, PIECE)
                    out.replace(path.parent / Path(name).name)
            part.unlink()
        else:
            part.replace(path)

    def _wait(self, again: int) -> None:
        if self.stop.wait(min(20, 2 ** again)):
            raise Stopped

    def _stream(self, file: dict, part: Path) -> None:
        with httpx.stream("GET", file["url"], headers={"Range": f"bytes={self._got}-"} if self._got else {}, follow_redirects=True, timeout=30) as r:
            r.raise_for_status()
            if self._got and r.status_code != 206:  # it can't carry on halfway: from the start then
                self._got = 0
            with open(part, "ab" if self._got else "wb") as f:
                for piece in r.iter_bytes(PIECE):
                    f.write(piece)
                    self._got += len(piece)
                    if self._got > file["size"]:
                        break
                    self._mark(len(piece))
                    if self.stop.is_set():
                        raise Stopped

    def _mark(self, more: int) -> None:
        now = time.monotonic()
        self._pace.append((now, (self._pace[-1][1] if self._pace else 0) + more))
        while self._pace[0][0] < now - 15:
            self._pace.pop(0)

    def bring(self, other: Path) -> int:
        """Use what another copy of the radio has already downloaded. Shares the files where Windows can, so they take no extra room."""
        count = 0
        for file in self.missing():
            for theirs in (other / file["path"], other.parent / file["path"]):
                if file.get("unpack") or not theirs.exists() or theirs.stat().st_size != file["size"] or fingerprint(theirs) != file["sha256"]:
                    continue
                mine = self.home / file["path"]
                mine.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(theirs, mine)
                except OSError:
                    shutil.copyfile(theirs, mine)
                count += 1
                break
        return count
