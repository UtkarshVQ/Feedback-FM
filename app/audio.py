"""Small audio helpers shared by the mocks and the asset scripts."""

from pathlib import Path

import numpy as np
import soundfile as sf

RATE = 48_000


def write(path: Path, audio: np.ndarray) -> float:
    """Save float audio (mono or stereo) and return its length in seconds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, np.clip(audio, -1, 1).astype(np.float32), RATE)
    return len(audio) / RATE


def normalise_peak(audio: np.ndarray, peak: float = 0.89) -> np.ndarray:
    top = np.abs(audio).max()
    return audio * (peak / top) if top > 0 else audio


def fade(audio: np.ndarray, seconds_in: float = 0.01, seconds_out: float = 0.01) -> np.ndarray:
    audio = audio.copy()
    a, b = int(seconds_in * RATE), int(seconds_out * RATE)
    shape = (-1,) + (1,) * (audio.ndim - 1)
    if a:
        audio[:a] *= np.linspace(0, 1, a).reshape(shape)
    if b:
        audio[-b:] *= np.linspace(1, 0, b).reshape(shape)
    return audio


def trim_end_silence(audio: np.ndarray, threshold_db: float = -50, keep_s: float = 0.3) -> np.ndarray:
    """ACE-Step pads songs with silence. Cut it, leaving a short natural tail."""
    level = np.abs(audio).max(axis=1) if audio.ndim == 2 else np.abs(audio)
    loud = np.flatnonzero(level > 10 ** (threshold_db / 20))
    return audio[: min(len(audio), loud[-1] + int(keep_s * RATE))] if len(loud) else audio[:0]
