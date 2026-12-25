"""Takes a song apart: how loud the singing is, ten times a second, and the band without its singer.

The band is exactly the song minus the singer, and plays quietly under the RJs.

Uses Hybrid Demucs from torchaudio (free, about 320MB, downloaded on first use).
Needs PyTorch, so it runs with ACE-Step's Python. About 3 seconds per song on the GPU.

    <ACE-Step-1.5>/.venv/Scripts/python music_server/vocals.py --cpu song.flac band.flac [song2.flac band2.flac ...]
"""

import sys

import numpy as np
import soundfile as sf
import torch
import torchaudio

STEP_S = 0.1
CHUNK_S, PAD_S = 8, 1

_bundle = torchaudio.pipelines.HDEMUCS_HIGH_MUSDB_PLUS
_model = None


def separate(path: str, band_path: str | None = None, cpu: bool = False) -> dict:
    """Measure the singing, and save the band if `band_path` is given.

    The model waits in system memory, so it takes no GPU memory while songs are being made."""
    global _model
    if _model is None:
        _model = _bundle.get_model().eval()
    device = "cuda" if torch.cuda.is_available() and not cpu else "cpu"
    rate = _bundle.sample_rate
    audio, source_rate = sf.read(path, always_2d=True, dtype="float32")
    x = torchaudio.functional.resample(torch.from_numpy(audio.T.copy()), source_rate, rate)
    x = x.expand(2, -1)
    length, scale = x.shape[1], x.std() + 1e-8
    chunk, pad = CHUNK_S * rate, PAD_S * rate
    x = torch.nn.functional.pad(x / scale, (pad, pad + chunk))
    singer = _model.sources.index("vocals")
    parts = []
    try:
        _model.to(device)
        with torch.inference_mode():
            for i in range(0, length, chunk):
                piece = x[None, :, i: i + chunk + 2 * pad].to(device)
                parts.append(_model(piece)[0, singer, :, pad:-pad].cpu())
    finally:
        _model.to("cpu")
        if device == "cuda":
            torch.cuda.empty_cache()
    singing = (torch.cat(parts, 1) * scale)[:, :length]
    if band_path:
        voice = torchaudio.functional.resample(singing, rate, source_rate).numpy().T[:len(audio)]
        voice = np.pad(voice, ((0, len(audio) - len(voice)), (0, 0)))
        sf.write(band_path, (audio - voice).clip(-1, 1), source_rate)
    stem = singing.numpy()
    n = int(STEP_S * rate)
    power = (stem[:, : length // n * n].reshape(2, -1, n) ** 2).mean(axis=(0, 2))
    return {"step_s": STEP_S, "vocal_db": [round(float(v), 1) for v in 10 * np.log10(power + 1e-10)]}


if __name__ == "__main__":
    cpu, files = "--cpu" in sys.argv, [a for a in sys.argv[1:] if a != "--cpu"]
    for song, band in zip(files[::2], files[1::2]):
        separate(song, band, cpu)
        print(band, flush=True)
