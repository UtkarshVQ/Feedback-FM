"""Takes a song apart on the processor, so the graphics card is free for the next one: how loud the singing is, ten times a second,
and the band without its singer, which plays quietly under the RJs.

Uses UVR's MDX-Net voice model (free, 30MB) through onnxruntime. No PyTorch.
"""

import os
import threading
from pathlib import Path

import librosa
import numpy as np
from scipy.signal import istft, stft

MODEL = Path(__file__).resolve().parent.parent / "models" / "singer.onnx"
SOURCE = "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR_MDXNET_9482.onnx"
RATE, FFT, HOP, HIGHEST, FRAMES = 44_100, 6144, 1024, 2048, 256  # what the model was made with
LOUDER = 1.035                                                   # it hears voices a little too quiet
EDGE = 24                                                        # frames at either end of a stretch that it can't judge well
STEP_S = 0.1
THREADS = min(6, max(2, (os.cpu_count() or 4) // 2))
_model, _lock = None, threading.Lock()


def available() -> bool:
    return MODEL.exists()


def _load():
    global _model
    with _lock:
        if _model is None:
            import onnxruntime as ort
            how = ort.SessionOptions()
            how.intra_op_num_threads = THREADS
            _model = ort.InferenceSession(str(MODEL), how, providers=["CPUExecutionProvider"])
    return _model


def singer(audio: np.ndarray, rate: int) -> np.ndarray:
    """Only the singing, from stereo sound, at the same rate and length."""
    model = _load()
    x = librosa.resample(audio.T.astype(np.float32), orig_sr=rate, target_sr=RATE, res_type="soxr_hq")
    window = np.hanning(FFT + 1)[:-1].astype(np.float32)
    how = {"fs": RATE, "window": window, "nperseg": FFT, "noverlap": FFT - HOP}
    z = stft(x, **how)[2] * window.sum()
    n, inner = z.shape[2], FRAMES - 2 * EDGE
    padded = np.pad(z[:, :HIGHEST], ((0, 0), (0, 0), (EDGE, EDGE + inner)))
    out = np.zeros_like(z)
    for at in range(0, n, inner):
        piece = padded[:, :, at: at + FRAMES]
        given = np.stack([part for channel in piece for part in (channel.real, channel.imag)])[None].astype(np.float32)
        given[:, :, :3] = 0
        found = model.run(None, {model.get_inputs()[0].name: given})[0][0]
        kept = (found[0::2] + 1j * found[1::2])[:, :, EDGE: EDGE + inner]
        room = min(inner, n - at)
        out[:, :HIGHEST, at: at + room] = kept[:, :, :room]
    voice = istft(out / window.sum(), **how)[1] * LOUDER
    voice = librosa.resample(voice.astype(np.float32), orig_sr=RATE, target_sr=rate, res_type="soxr_hq").T
    return np.pad(voice, ((0, max(0, len(audio) - len(voice))), (0, 0)))[: len(audio)]


def loudness(voice: np.ndarray, rate: int) -> list[float]:
    n = int(STEP_S * rate)
    power = (voice[: len(voice) // n * n].reshape(-1, n * 2) ** 2).mean(axis=1)
    return [round(float(v), 1) for v in 10 * np.log10(power + 1e-10)]
