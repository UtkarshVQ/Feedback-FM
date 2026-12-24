"""How loud the singing is, ten times a second, found by separating the vocals from the band.

Uses Hybrid Demucs from torchaudio (free, about 320MB, downloaded on first use).
Needs PyTorch, so it runs with ACE-Step's Python. About 3 seconds per song on the GPU.
"""

import numpy as np
import soundfile as sf
import torch
import torchaudio

STEP_S = 0.1
CHUNK_S, PAD_S = 8, 1

_bundle = torchaudio.pipelines.HDEMUCS_HIGH_MUSDB_PLUS
_model = None


def vocal_levels(path: str) -> dict:
    """The model waits in system memory, so it takes no GPU memory while songs are being made."""
    global _model
    if _model is None:
        _model = _bundle.get_model().eval()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rate = _bundle.sample_rate
    audio, source_rate = sf.read(path, always_2d=True, dtype="float32")
    x = torchaudio.functional.resample(torch.from_numpy(audio.T.copy()), source_rate, rate)
    x = x.expand(2, -1)
    length, scale = x.shape[1], x.std() + 1e-8
    chunk, pad = CHUNK_S * rate, PAD_S * rate
    x = torch.nn.functional.pad(x / scale, (pad, pad + chunk))
    singing = _model.sources.index("vocals")
    parts = []
    try:
        _model.to(device)
        with torch.inference_mode():
            for i in range(0, length, chunk):
                piece = x[None, :, i: i + chunk + 2 * pad].to(device)
                parts.append(_model(piece)[0, singing, :, pad:-pad].cpu())
    finally:
        _model.to("cpu")
        if device == "cuda":
            torch.cuda.empty_cache()
    stem = (torch.cat(parts, 1) * scale).numpy()[:, :length]
    n = int(STEP_S * rate)
    power = (stem[:, : length // n * n].reshape(2, -1, n) ** 2).mean(axis=(0, 2))
    return {"step_s": STEP_S, "vocal_db": [round(float(v), 1) for v in 10 * np.log10(power + 1e-10)]}
