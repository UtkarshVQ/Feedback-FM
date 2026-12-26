"""The blind test: two songs, one made with a request and one without it. Which is which?

evaluation/make_pairs.py makes the songs, in data/pairs/. The page is web/blind.html. Which song
is which never leaves the server until every pair has been answered.
"""

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import config


class Pick(BaseModel):
    id: str
    choice: Literal["a", "b", "neither", "absent"]


def routes(folder: Path = config.DATA / "pairs") -> APIRouter:
    router = APIRouter(prefix="/api/blind")

    def read(name: str, empty):
        try:
            return json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty

    def pairs() -> list[dict]:
        return [p for p in read("pairs.json", []) if all((folder / f"{p['id']}_{x}.flac").exists() for x in "ab")]

    @router.get("")
    async def everything():
        """The results only come once every pair is answered."""
        songs, picks = pairs(), read("picks.json", {})
        done = bool(songs) and all(p["id"] in picks for p in songs)
        out = {"pairs": [{"id": p["id"], "genre": p["genre"], "request": p["request"], "picked": picks.get(p["id"])} for p in songs], "results": None}
        if done:
            out["results"] = [{"request": p["request"], "kind": p["kind"], "right": picks[p["id"]] == p["asked"], "picked": picks[p["id"]], "asked": p["asked"]} for p in songs]
        return out

    @router.post("")
    async def pick(want: Pick):
        if want.id not in {p["id"] for p in pairs()}:
            raise HTTPException(404, "that pair is gone")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "picks.json").write_text(json.dumps({**read("picks.json", {}), want.id: want.choice}), encoding="utf-8")
        return {"ok": True}

    @router.post("/again")
    async def again():
        (folder / "picks.json").unlink(missing_ok=True)
        return {"ok": True}

    @router.get("/{pair}/{which}")
    async def song(pair: str, which: Literal["a", "b"]):
        if pair not in {p["id"] for p in pairs()}:
            raise HTTPException(404, "that pair is gone")
        return FileResponse(folder / f"{pair}_{which}.flac")

    return router
