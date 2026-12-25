"""How the RJs sound: the natural voices, with the simple ones as a backup, polished like a radio microphone."""

import asyncio
import random
import re
import threading
import uuid
from pathlib import Path

import numpy as np
import pedalboard as pb
import soundfile as sf

from ..hosts import HOSTS, Host
from ..models import Speech
from .base import ProviderError
from .chatterbox import VOICES, Chatterbox
from .kokoro import FILES as KOKORO_FILES
from .kokoro import Kokoro

LEVEL = 0.12      # average loudness, so every voice and sentence matches
PIECE = 220       # longest text to speak in one go: beyond this the voice may wander
PAUSE_S = 0.12
PACE = {"dry": 0.33, "lively": 0.285}  # seconds a word: a radio host has time
MOST_STRETCH, MOST_PAUSE = 1.14, 2.6
QUICKEST, SLOWEST = 0.13, 0.95  # seconds a word: outside this, words were skipped or something went wrong
TAG = re.compile(r"\s*[\[<][a-z ]+[\]>]\s*", re.I)


def plain(text: str) -> str:
    """Without the [chuckle]s: for captions, and voices that can't laugh."""
    return re.sub(r"\s+([,.!?])", r"\1", TAG.sub(" ", text)).strip()


class Voices:
    name = "voices"

    def __init__(self, natural: Chatterbox | None = None, simple: Kokoro | None = None):
        self.natural, self.simple = natural or Chatterbox(), simple or Kokoro()

    @staticmethod
    def available() -> bool:
        return Chatterbox.available() or all(f.exists() for f in KOKORO_FILES)

    def load(self) -> None:
        (self.natural if self.natural.available() else self.simple).load()

    def quick(self, host: Host, rng: random.Random) -> Speech | None:
        """A ready-made "mm-hm" for while the real answer is on its way."""
        clips = sorted(VOICES.glob(f"{host.voice}_quick_*.wav"))
        if not clips:
            return None
        path = rng.choice(clips)
        return Speech(path=path, seconds=sf.info(path).duration, text="")

    def _natural(self, text: str, host: Host, urgent: bool) -> tuple[np.ndarray, int]:
        pieces = []
        for piece in in_pieces(text):
            words = max(1, len(plain(piece).split()))
            for _ in range(2):
                audio = self.natural.render(piece, host.voice, urgent=urgent)
                audio = _trim(audio)
                if QUICKEST * words < len(audio) / 24000 < 1.5 + SLOWEST * words:
                    break
            else:
                raise ProviderError("the voice stumbled twice")
            pieces += [paced(audio, 24000, PACE[host.style] * words), np.zeros(int(PAUSE_S * 24000), np.float32)]
        return np.concatenate(pieces[:-1]), 24000

    def _speak(self, text: str, host: Host, urgent: bool) -> tuple[np.ndarray, int]:
        if self.natural.available():
            try:
                return self._natural(text, host, urgent)
            except Exception as e:  # any trouble there: a plainer voice is better than none
                print(f"voice: {type(e).__name__}: {e}")
        return self.simple.render(plain(text), host.backup, host.speed)

    async def speak(self, text: str, folder: Path, host: Host | None = None, urgent: bool = True) -> Speech:
        path = folder / f"{uuid.uuid4().hex}.wav"

        def work() -> float:
            audio, rate = self._speak(text, host or HOSTS["rakim"], urgent)
            audio = on_air(audio, rate)
            path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(path, audio, rate)
            return len(audio) / rate
        try:
            seconds = await asyncio.to_thread(work)
        except ProviderError:
            raise
        except Exception as e:  # odd characters can upset it: the words are still shown
            raise ProviderError(f"voice: {type(e).__name__}: {e}") from e
        return Speech(path=path, seconds=seconds, text=plain(text))


def in_pieces(text: str) -> list[str]:
    """Whole sentences, as many together as fit: a voice reads better with some run-up."""
    out: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+", text.strip()):
        if out and len(out[-1]) + len(part) < PIECE:
            out[-1] += " " + part
        elif part:
            out.append(part)
    return out


def paced(x: np.ndarray, rate: int, seconds: float) -> np.ndarray:
    """Slow a rushed reading down towards `seconds`: the words a little, the pauses more, as a person would."""
    slower = min(MOST_STRETCH, seconds / (len(x) / rate))
    if slower < 1.03:
        return x
    x = pb.time_stretch(x.astype(np.float32), rate, stretch_factor=1 / slower)[0]
    step = rate // 100
    level = np.sqrt((x[: len(x) // step * step].reshape(-1, step) ** 2).mean(axis=1))
    edges = np.flatnonzero(np.diff(np.concatenate([[False], level < 0.04 * level.max(), [False]]).astype(int)))
    pauses = [(a * step, b * step) for a, b in zip(edges[::2], edges[1::2]) if b - a >= 12 and a > 0 and b < len(level)]
    room = sum(b - a for a, b in pauses)
    if not room:
        return x
    longer = min(MOST_PAUSE - 1, max(0, seconds * rate - len(x)) / room)
    out, done = [], 0
    for a, b in pauses:  # the extra goes in the middle of a pause, where there is nothing to hear
        middle, fade = (a + b) // 2, np.linspace(1, 0, step)
        before, after = x[done:middle].copy(), x[middle:]
        before[-step:] *= fade[-len(before):] if len(before) < step else fade
        after[:step] *= fade[::-1]
        out += [before, np.zeros(int((b - a) * longer), x.dtype)]
        done = middle
    return np.concatenate([*out, x[done:]])


def _trim(x: np.ndarray) -> np.ndarray:
    """Cut silence off both ends."""
    loud = np.flatnonzero(np.abs(x) > 0.01 * (np.abs(x).max() + 1e-9))
    return x[max(0, loud[0] - 480): loud[-1] + 2400] if len(loud) else x


_desk = threading.local()


def on_air(audio: np.ndarray, rate: int) -> np.ndarray:
    """What a radio microphone and desk do to a voice: less rumble, more body and presence, even loudness."""
    if not hasattr(_desk, "board"):
        _desk.board = pb.Pedalboard([pb.HighpassFilter(75), pb.LowShelfFilter(180, 2), pb.PeakFilter(3200, 2, 0.8),
                                     pb.Compressor(threshold_db=-24, ratio=3, attack_ms=4, release_ms=120)])
    x = audio / (np.sqrt((audio**2).mean()) + 1e-9) * 0.1
    x = _desk.board(np.pad(x, (0, rate // 20)).astype(np.float32), rate, reset=True)
    loud = np.sqrt((x**2).mean()) + 1e-9
    return np.clip(np.tanh(x * LEVEL / loud), -0.95, 0.95)
