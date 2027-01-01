"""Real songs on a graphics card with 4GB: acestep.cpp, a small C++ version of the ACE-Step 1.5 music model, running as its own program.

It loads one part of the model at a time and unloads it again, so the card never holds more than one. Whatever else a song needs,
finding the singer and timing the words, happens here on the processor.
"""

import asyncio
import os
import time
import uuid
from email.parser import BytesParser
from pathlib import Path

import httpx
import soundfile as sf

from .. import languages, timing, unmix
from ..models import GeneratedSong, SongRequest
from ..prompts import style_prompt, with_solo
from .base import NotReady, ProviderError

POLL_S = 0.4
MOST_MISSED = 5  # bad answers in a row
# The careful model, and one that is half careful and half fast, made for few steps. ENGINE_SPEED in .env picks one.
# Otherwise it starts careful and changes to quick on a computer that can't keep up. ENGINE_INFERENCE_STEPS and so on change one setting of either
CAREFUL = {"synth_model": "acestep-v15-sft-Q5_K_M.gguf", "inference_steps": 32, "guidance_scale": 7.0, "shift": 1.0}
QUICK = {"synth_model": "acestep-v15-sftturbo50-Q8_0.gguf", "inference_steps": 8, "guidance_scale": 1.0, "shift": 3.0}
TOO_SLOW, TWICE = 0.75, 2  # taking this much of a song's own length to make it, so many times in a row


def time_limit(seconds: float) -> float:
    """Several times what a laptop needs."""
    return 120 + 3 * seconds


class Engine:
    name = "engine"

    def __init__(self, url: str | None = None, transport: httpx.AsyncBaseTransport | None = None, words=None):
        self._http = httpx.AsyncClient(base_url=url or os.getenv("ENGINE_URL", "http://127.0.0.1:8021"), timeout=60, transport=transport)
        self._words = words  # a Whisper to time the lyrics with: see ears.py
        self.took: dict[str, float] = {}  # of the last song, in seconds
        self.speed, self._slow = os.getenv("ENGINE_SPEED", "").strip().lower() or "auto", 0

    async def _call(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = await self._http.request(method, path, **kw)
            r.raise_for_status()
            return r
        except httpx.ConnectError as e:
            raise NotReady("the music engine isn't answering yet") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"music engine: {type(e).__name__} {e}") from e

    def order(self, request: SongRequest) -> dict:
        """What to make, in the engine's own words."""
        state, star = request.state, request.state.lead or (request.arrangement.star if request.arrangement else "")
        sung = state.has_vocals and request.lyrics
        out = {"caption": style_prompt(state, request.arrangement), "lyrics": with_solo(request.lyrics.text, star) if sung else "[Instrumental]", "vocal_language": languages.code(state.language),
               "duration": request.seconds, "bpm": state.bpm, "keyscale": state.key, "timesignature": "4", "seed": request.seed, "output_format": "wav16"}
        for name, usual in (QUICK if self.speed == "quick" else CAREFUL).items():
            value = os.getenv(f"ENGINE_{name.upper()}", "").strip()
            out[name] = type(usual)(value) if value else usual
        return out

    async def _wait(self, job: str, limit_s: float) -> None:
        deadline, missed = time.monotonic() + limit_s, 0
        while time.monotonic() < deadline:
            try:
                status = (await self._call("GET", "/job", params={"id": job})).json()["status"]
                missed = 0
            except NotReady:
                raise
            except (ProviderError, KeyError, ValueError) as e:  # the song is still being made: one bad answer isn't worth losing it
                missed += 1
                if missed > MOST_MISSED:
                    raise ProviderError("the music engine has stopped making sense") from e
                status = "running"
            if status == "done":
                return
            if status in ("failed", "cancelled"):
                raise ProviderError(f"the music engine {status} the song")
            await asyncio.sleep(POLL_S)
        raise ProviderError(f"no song after {limit_s:.0f}s")

    async def generate(self, request: SongRequest, folder: Path) -> GeneratedSong:
        started = time.monotonic()
        job = str((await self._call("POST", "/synth", json=self.order(request))).json()["id"])
        try:
            await self._wait(job, time_limit(request.seconds))
            answer = await self._call("GET", "/job", params={"id": job, "result": 1})
        except (asyncio.CancelledError, ProviderError):
            try:
                await asyncio.shield(self._call("POST", "/job", params={"id": job, "cancel": 1}))
            except ProviderError:
                pass
            raise
        path = folder / f"{uuid.uuid4().hex}.flac"
        self.took = {"music": time.monotonic() - started}
        sound = sound_in(answer)
        lyrics = request.lyrics.text if request.state.has_vocals and request.lyrics else ""
        details = await asyncio.to_thread(self._finish, sound, path, lyrics)
        self._keep_up(request.seconds)
        return GeneratedSong(path=path, seconds=request.seconds, provider=self.name, title=request.lyrics.title if request.lyrics else None, **details)

    def _keep_up(self, seconds: float) -> None:
        """Songs that take almost as long to make as to play would run out."""
        self._slow = self._slow + 1 if sum(self.took.values()) > TOO_SLOW * seconds else 0
        if self.speed == "auto" and self._slow >= TWICE:
            self.speed = "quick"
            print("This computer can't keep up with the careful music model, so the quick one takes over.", flush=True)

    def _finish(self, sound: bytes, path: Path, lyrics: str) -> dict:
        """Save the song and measure it. Runs in a thread. The measurements are extras: a song is never lost over them."""
        import io
        try:
            audio, rate = sf.read(io.BytesIO(sound), always_2d=True, dtype="float32")
        except (sf.LibsndfileError, RuntimeError) as e:
            raise ProviderError("the music engine sent no sound") from e
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(path, audio, rate)
        details: dict = {}
        if not lyrics or not unmix.available():
            return details
        started = time.monotonic()
        try:
            voice = unmix.singer(audio, rate)
            band = path.with_suffix(".band.flac")
            sf.write(band, (audio - voice).clip(-1, 1), rate)
            details = {"band": band, "vocal_db": unmix.loudness(voice, rate)}
            self.took["singer"] = time.monotonic() - started
            started = time.monotonic()
            if self._words:
                details["lyric_lines"] = timing.lines(voice, rate, lyrics, self._words.load())
            self.took["words"] = time.monotonic() - started
        except Exception as e:
            print(f"Couldn't measure the song: {type(e).__name__}: {e}", flush=True)
        return details


def sound_in(answer: httpx.Response) -> bytes:
    """The engine sends the song in several parts, and one of them is the sound."""
    kind = answer.headers.get("content-type", "")
    if kind.startswith("audio/"):
        return answer.content
    parts = BytesParser().parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + answer.content)
    for part in parts.walk() if parts.is_multipart() else ():
        if part.get_content_maintype() == "audio":
            return part.get_payload(decode=True)
    raise ProviderError("the music engine sent no sound")
