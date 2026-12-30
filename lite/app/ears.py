"""Turns what the listener says into text, on this computer's CPU (Whisper, free).

Only used when the live voice (providers/live.py), which hears for itself, isn't available.

The page sends plain 16kHz sound while the button is held. Nothing is saved, and only
the resulting text goes any further.
"""

import asyncio
import os
import sys
import threading
import types

import numpy as np

from .places import MODELS

RATE = 16_000
MAX_S = 30
HINT = "Talking to a radio host, Rakim or Luna, about music: play, pause, skip, slower, faster, BPM, drum and bass, lo-fi, vocoder, chill rap."


def is_silent(sound: bytes) -> bool:
    """A click, or a muted microphone."""
    audio = np.frombuffer(sound[: len(sound) // 2 * 2], "<i2")
    return len(audio) < 0.3 * RATE or np.abs(audio.astype(np.int32)).max() < 330


def _whisper():
    """Whisper, without the video library it uses to open files (PyAV: large, and partly GPL). It only ever gets plain sound from us."""
    try:
        import av  # noqa: F401
    except ImportError:
        sys.modules["av"] = types.ModuleType("av")
    from faster_whisper import WhisperModel
    return WhisperModel


class Ears:
    def __init__(self, size: str | None = None):
        self._size, self._model, self._lock = size or os.getenv("WHISPER_MODEL", "small.en"), None, threading.Lock()

    def load(self):
        with self._lock:
            if self._model is None:
                WhisperModel, ours = _whisper(), MODELS / f"whisper-{self._size}"
                if os.getenv("FEEDBACK_DESK") and not (ours / "model.bin").exists():
                    raise FileNotFoundError("not downloaded yet")  # the app fetches it itself, where you can see it
                self._model = WhisperModel(str(ours) if (ours / "model.bin").exists() else self._size, device="cpu", compute_type="int8", cpu_threads=min(6, max(2, (os.cpu_count() or 4) // 2)),
                                           download_root=str(MODELS))
            return self._model

    def _hear(self, sound: bytes) -> str:
        if is_silent(sound):  # Whisper makes things up from silence
            return ""
        audio = np.frombuffer(sound[: len(sound) // 2 * 2], "<i2").astype(np.float32) / 32768
        audio = audio / max(0.1, np.abs(audio).max())
        parts, _ = self.load().transcribe(audio[: MAX_S * RATE], language="en", beam_size=1, vad_filter=True, condition_on_previous_text=False,
                                          initial_prompt=HINT)
        return " ".join(p.text.strip() for p in parts if p.no_speech_prob < 0.7).strip()

    async def hear(self, sound: bytes) -> str:
        return await asyncio.to_thread(self._hear, sound)
