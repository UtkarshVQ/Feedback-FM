"""The backup voices: Kokoro, a small free speech model that runs on the CPU. Clear, but reads everything out like a notice.

Needs two files in models/, which scripts/get_models.py downloads.
"""

import os
import threading
from pathlib import Path

import numpy as np

from .base import ProviderError

MODELS = Path(__file__).resolve().parent.parent.parent / "models"
FILES = MODELS / "kokoro-v1.0.onnx", MODELS / "voices-v1.0.bin"


class Kokoro:
    def __init__(self):
        self._model, self._lock = None, threading.Lock()

    def load(self) -> None:
        with self._lock:
            self._load()

    def _load(self):
        if self._model is None:
            if not all(f.exists() for f in FILES):
                raise ProviderError("the voice files are missing: run scripts/get_models.py")
            import onnxruntime
            from kokoro_onnx import Kokoro as Model
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = min(6, max(2, (os.cpu_count() or 4) // 2))  # leave room for everything else
            session = onnxruntime.InferenceSession(str(FILES[0]), options, providers=["CPUExecutionProvider"])
            self._model = Model.from_session(session, str(FILES[1]))
        return self._model

    def render(self, text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
        with self._lock:
            return self._load().create(text, voice=voice or "am_michael", speed=speed, lang="en-gb" if voice.startswith("b") else "en-us")
