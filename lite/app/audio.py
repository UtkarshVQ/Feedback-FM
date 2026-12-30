"""Small audio helpers shared by the mocks and the asset scripts."""

import io
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import filtfilt, iirnotch, istft, stft, welch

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


def soften(audio: np.ndarray, strength: float = 0.3) -> np.ndarray:
    """Take the edge off: remove the faint whistle the music model leaves near
    15kHz, and turn down the 4-13kHz band whenever a hit makes it jump out.

    `strength` 0 does only the whistle, 1 is for genres with busy, buzzy drums.
    """
    f, power = welch(audio.mean(axis=1), RATE, nperseg=8192)
    db = 10 * np.log10(power + 1e-15)
    for i in np.flatnonzero((f > 12_000) & (f < 16_500)):
        nearby = db[i - 40: i + 41]
        if db[i] == nearby.max() and db[i] - np.median(nearby) > 6:
            audio = filtfilt(*iirnotch(f[i], 60, RATE), audio, axis=0)
    if strength <= 0 or len(audio) < RATE:
        return audio
    f, _, z = stft(audio.T, RATE, nperseg=1024)
    for low, high in ((4000, 6500), (6500, 9500), (9500, 13_000)):
        band = (f >= low) & (f < high)
        level = 10 * np.log10((np.abs(z[:, band]) ** 2).mean(axis=(0, 1)) + 1e-12)
        usual = np.percentile(level, 50)
        cut = np.clip((level - usual - 2) * 0.6, 0, 9) * strength + 2.5 * strength
        cut = np.convolve(np.pad(cut, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
        z[:, band] *= 10 ** (-cut / 20)
    return istft(z, RATE, nperseg=1024)[1].T[: len(audio)]


def as_mp3(path: Path, squeeze: float = 0.1) -> bytes:
    """The song as an MP3, of high quality unless squeezed (up to 1). One that already is an MP3 goes out as it is."""
    if path.suffix == ".mp3":
        return path.read_bytes()
    audio, rate = sf.read(path, always_2d=True, dtype="float32")
    out = io.BytesIO()
    sf.write(out, audio, rate, format="MP3", subtype="MPEG_LAYER_III", compression_level=squeeze)
    return out.getvalue()
