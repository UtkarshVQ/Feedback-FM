"""The backup voices: Kokoro, a small free speech model that runs on the CPU. Clear, but reads everything out like a notice.

Needs two files in models/, which downloads.py fetches.
"""

import json
import os
import re
import threading

import numpy as np

from ..places import MODELS
from .base import ProviderError
from .pronounce import SPEECH, sounds

FILES = MODELS / "kokoro-v1.0.onnx", MODELS / "voices-v1.0.bin"
RATE, LONGEST, PAUSE_S = 24000, 500, .25  # LONGEST: how many sounds it can read in one go


def in_goes(said: str) -> list[str]:
    """Whole sentences, as many together as it can read in one go. A very long one is cut at a comma, or a space."""
    out = [""]
    for part in re.findall(r".+?(?:[.!?…]+\s+|$)", said, re.S):
        while len(part) > LONGEST:
            cut = max(part.rfind(", ", 0, LONGEST) + 1, 0) or max(part.rfind(" ", 0, LONGEST), 0) or LONGEST
            out.append(part[:cut])
            part = part[cut:].lstrip()
        if len(out[-1]) + len(part) > LONGEST:
            out.append("")
        out[-1] += part
    return [x.strip() for x in out if x.strip()]


def _trim(x: np.ndarray) -> np.ndarray:
    loud = np.flatnonzero(np.abs(x) > .01 * (np.abs(x).max() + 1e-9))
    return x[max(0, loud[0] - 480): loud[-1] + 1200] if len(loud) else x


class Kokoro:
    def __init__(self):
        self._model, self._lock = None, threading.Lock()

    def load(self) -> None:
        with self._lock:
            self._load()

    def _load(self):
        if self._model is None:
            if not all(f.exists() for f in FILES):
                raise ProviderError("the voice files are missing")
            import onnxruntime
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = min(6, max(2, (os.cpu_count() or 4) // 2))  # leave room for everything else
            self._voices, self._numbers = np.load(FILES[1]), json.loads((SPEECH / "sounds.json").read_text(encoding="utf-8"))
            self._model = onnxruntime.InferenceSession(str(FILES[0]), options, providers=["CPUExecutionProvider"])
            self._names = [i.name for i in self._model.get_inputs()]  # its words, manner and pace, in that order
        return self._model

    def _read(self, said: str, voice: str, speed: float) -> np.ndarray:
        numbers = [self._numbers[c] for c in said if c in self._numbers]
        if not numbers:
            raise ProviderError("there was nothing to say")
        tokens, style, pace = self._names
        return self._model.run(None, {tokens: np.array([[0, *numbers, 0]], np.int64), style: self._voices[voice][len(numbers) - 1].astype(np.float32), pace: np.array([speed], np.float32)})[0].ravel()

    def render(self, text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
        voice = voice or "am_michael"
        with self._lock:
            self._load()
            parts = [p for go in in_goes(sounds(text, voice.startswith("b"))) for p in (_trim(self._read(go, voice, speed)), np.zeros(int(PAUSE_S * RATE), np.float32))]
        if not parts:
            raise ProviderError("there was nothing to say")
        return np.concatenate(parts[:-1]), RATE
