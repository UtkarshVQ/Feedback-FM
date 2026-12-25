"""The RJs' voices: Kokoro, a small free speech model that runs on the CPU.

Needs two files in models/, which scripts/get_models.py downloads.
"""

import asyncio
import os
import threading
import uuid
from pathlib import Path

import numpy as np
import soundfile as sf

from ..models import Speech
from .base import ProviderError

MODELS = Path(__file__).resolve().parent.parent.parent / "models"
FILES = MODELS / "kokoro-v1.0.onnx", MODELS / "voices-v1.0.bin"
LEVEL = 0.12  # average loudness, so every voice and sentence matches


class Kokoro:
    name = "kokoro"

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

    def _render(self, text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
        with self._lock:
            audio, rate = self._load().create(text, voice=voice or "am_michael", speed=speed, lang="en-gb" if voice.startswith("b") else "en-us")
        loud = np.sqrt((audio**2).mean()) + 1e-9
        return np.clip(np.tanh(audio * LEVEL / loud), -0.95, 0.95), rate

    async def speak(self, text: str, folder: Path, voice: str = "", speed: float = 1.0) -> Speech:
        path = folder / f"{uuid.uuid4().hex}.wav"

        def work() -> float:
            audio, rate = self._render(text, voice, speed)
            path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(path, audio.astype(np.float32), rate)
            return len(audio) / rate
        try:
            seconds = await asyncio.to_thread(work)
        except ProviderError:
            raise
        except Exception as e:  # odd characters can upset it: the words are still shown
            raise ProviderError(f"voice: {type(e).__name__}: {e}") from e
        return Speech(path=path, seconds=seconds, text=text)
