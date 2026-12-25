"""Radio-voice babble standing in for Kokoro. The words are shown as captions."""

import asyncio
import re
import uuid
import zlib
from pathlib import Path

import numpy as np

from ..audio import RATE, normalise_peak, write
from ..models import Speech

VOWELS = {"a": (750, 1200), "e": (500, 1800), "i": (320, 2200), "o": (480, 900), "u": (340, 800), "y": (320, 2200)}


def render(text: str) -> np.ndarray:
    rng = np.random.default_rng(zlib.crc32(text.encode()))
    pieces, pitch = [], 115.0
    for word in re.findall(r"[A-Za-z0-9']+|[.,!?]", text):
        if word in ".,!?":
            pieces.append(np.zeros(int(RATE * (0.12 if word == "," else 0.28))))
            pitch = 115.0
            continue
        for vowel in re.findall(r"[aeiouy]+", word.lower()) or ["a"]:
            t = np.arange(int(RATE * rng.uniform(0.11, 0.17))) / RATE
            pitch = max(85.0, pitch * rng.uniform(0.96, 1.03))
            f1, f2 = VOWELS[vowel[0]]
            tone = sum((np.exp(-(((pitch * n - f1) / 180) ** 2)) + 0.6 * np.exp(-(((pitch * n - f2) / 250) ** 2)) + 0.04)
                       * np.sin(2 * np.pi * pitch * n * t) for n in range(1, 24))
            pieces.append(tone * np.sin(np.pi * np.linspace(0, 1, len(t))) ** 0.6)
        pieces.append(np.zeros(int(RATE * 0.04)))
    return normalise_peak(np.concatenate(pieces or [np.zeros(RATE // 4)]), 0.7)


class MockSpeech:
    name = "mock"

    async def speak(self, text: str, folder: Path, voice: str = "", speed: float = 1.0) -> Speech:
        path = folder / f"{uuid.uuid4().hex}.wav"
        seconds = await asyncio.to_thread(lambda: write(path, render(text)))
        return Speech(path=path, seconds=seconds, text=text)
