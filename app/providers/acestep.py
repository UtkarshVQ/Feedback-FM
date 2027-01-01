"""Real songs from ACE-Step, running as its own server (music_server/launch.py)."""

import asyncio
import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from .. import languages
from ..models import GeneratedSong, SongRequest
from ..prompts import style_prompt, with_solo
from .base import NotReady, ProviderError

POLL_S = 0.5
MOST_MISSED = 5  # bad answers in a row
CLEAR = 0.03     # an instrument scoring less than this can't be heard (docs/PLAN.md has the measurements)


def time_limit(seconds: float) -> float:
    """More than twice what each length takes: about 17s for a minute of music, 37s for two."""
    return 40 + 0.5 * seconds


class AceStep:
    name = "acestep"

    def __init__(self, url: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self._http = httpx.AsyncClient(base_url=url or os.getenv("ACESTEP_URL", "http://127.0.0.1:8001"), timeout=30, transport=transport,
                                       limits=httpx.Limits(keepalive_expiry=2))  # the server hangs up after 5 quiet seconds: let go first
        self._abandoned: str | None = None  # a job we gave up on but which still has the GPU

    async def _call(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = await self._http.request(method, path, **kw)
            r.raise_for_status()
            return r
        except httpx.ConnectError as e:
            raise NotReady("the music server isn't answering yet") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"music server: {type(e).__name__} {e}") from e

    async def _wait(self, task: str, limit_s: float) -> dict | None:
        """The finished job, or None if it is still going when time runs out."""
        deadline, missed = time.monotonic() + limit_s, 0
        while time.monotonic() < deadline:
            try:
                job = (await self._call("POST", "/query_result", json={"task_id_list": [task]})).json()["data"][0]
                missed = 0
            except NotReady:
                raise
            except ProviderError:  # the song is still being made: one bad answer isn't worth losing it
                missed += 1
                if missed > MOST_MISSED:
                    raise
                await asyncio.sleep(POLL_S)
                continue
            if job["status"] != 0:
                return job
            await asyncio.sleep(POLL_S)
        return None

    async def generate(self, request: SongRequest, folder: Path) -> GeneratedSong:
        """A song, or the better of two if the instrument it is built around can't be heard in the first."""
        first = await self._take(request, request.seed, folder)
        if first.star_heard is None or first.star_heard >= CLEAR:
            return first
        try:
            second = await self._take(request, request.seed + 1, folder)
        except ProviderError:
            return first
        except asyncio.CancelledError:
            self._drop(first)
            raise
        if (second.star_heard or 0) > first.star_heard:
            first, second = second, first
        self._drop(second)
        return first

    @staticmethod
    def _drop(song: GeneratedSong) -> None:
        for path in (song.path, song.band):
            if path:
                path.unlink(missing_ok=True)

    async def _take(self, request: SongRequest, seed: int, folder: Path) -> GeneratedSong:
        state, sings = request.state, request.state.has_vocals
        star = state.lead or (request.arrangement.star if request.arrangement else "")
        if self._abandoned:  # jobs can't be cancelled, so let the old one finish first
            old = await self._wait(self._abandoned, 60)
            if old is None:
                raise ProviderError("an earlier song is still stuck on the GPU")
            self._abandoned = None
            await self._fetch(old, None)
        limit = time_limit(request.seconds)
        task = (await self._call("POST", "/release_task", json={
            "prompt": style_prompt(state, request.arrangement), "lyrics": with_solo(request.lyrics.text, star) if sings and request.lyrics else "[Instrumental]",
            "vocal_language": languages.code(state.language), "audio_duration": request.seconds, "bpm": state.bpm, "key_scale": state.key, "time_signature": "4",
            "thinking": False,  # no planning first: it is slower and drowns out the instruments that were asked for
            "use_cot_caption": False, "use_cot_language": False, "inference_steps": 32, "guidance_scale": 7.0, "batch_size": 1,
            "audio_format": "flac", "use_random_seed": False, "seed": seed,
        })).json()["data"]["task_id"]
        try:
            job = await self._wait(task, limit)
        except (asyncio.CancelledError, ProviderError):
            self._abandoned = task
            raise
        if job is None:
            self._abandoned = task
            raise ProviderError(f"no song after {limit:.0f}s")
        path = folder / f"{uuid.uuid4().hex}.flac"
        details = await self._fetch(job, path, star)
        if details is None:
            raise ProviderError(f"song failed: {str(job)[:300]}")
        band = path.with_suffix(".band.flac")
        return GeneratedSong(path=path, band=band if details.get("band") else None, seconds=request.seconds, provider=self.name, title=request.lyrics.title if request.lyrics else None,
                             lyric_lines=details.get("lines", []), vocal_db=details.get("vocal_db"), star_heard=details.get("heard"), parts=details.get("parts") or {})

    async def _fetch(self, job: dict, path: Path | None, star: str | None = None) -> dict | None:
        """Copy the song to `path` (or drop it if None), then delete the server's copy."""
        items = json.loads(job.get("result") or "[]")
        url = items[0].get("file") if items else None
        if job["status"] != 1 or not url:
            return None
        served = parse_qs(urlparse(url).query).get("path", [""])[0]
        details = {}
        if path:
            audio = await self._call("GET", url)
            path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(path.write_bytes, audio.content)
            details = (await self._call("GET", "/radio/song", params={"path": served})).json()
            if details.get("band"):
                audio = await self._call("GET", "/v1/audio", params={"path": details["band"]})
                await asyncio.to_thread(path.with_suffix(".band.flac").write_bytes, audio.content)
            if star:
                try:
                    details["heard"] = (await self._call("GET", "/radio/heard", params={"path": served, "instrument": star})).json()["heard"]
                except (ProviderError, KeyError, ValueError):  # an extra: never lose a finished song over it
                    pass
        await self._call("DELETE", "/radio/song", params={"path": served})
        return details
