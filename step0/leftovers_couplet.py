"""Leftovers, last step: longer_leftovers.py got everything right except the first two lines of verse 2.

This opens up three bars for them (borrowed from verse 1) and has only those lines sung again.
The model loses its place in a long song, so it is given just the second half, where the missing
lines come first. The rest, with the original ending, is kept as it is.

    .venv\\Scripts\\python step0\\leftovers_couplet.py     (with the radio's music server running)
"""
import json
import re
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel
from longer_leftovers import OUT, STYLE
from repaint import repaint

HERE = Path(__file__).resolve().parent
END_CHORUS, SECOND_COUPLET = 34.92, 40.54   # bar lines in the earlier takes
BORROW = (1.44, 9.85)                       # the same three bars in verse 1
COUPLET = "I set a camera by the door I dusted flour on the floor"
TAKES = [(base, seed, strength) for base in ("02", "09") for seed, strength in ((811, 0.6), (812, 0.8), (815, 0.95), (821, 0.8), (830, 0.95))]


def join(parts, rate):
    n = int(0.03 * rate)
    x = np.linspace(0, 1, n)[:, None]
    out = parts[0]
    for p in parts[1:]:
        out = np.concatenate([out[:-n], out[-n:] * (1 - x) + p[:n] * x, p[n:]])
    return out


if __name__ == "__main__":
    song, rate = sf.read(HERE / "output" / "lm_int8_offload-off" / "13_leftovers.flac", always_2d=True)
    lyrics = (HERE / "lyrics" / "leftovers_extended.txt").read_text(encoding="utf-8").replace("sauce on my sleeve", "sauce on your sleeve")
    lyrics = lyrics[lyrics.index("[Verse 2]"):].replace("[Verse 2]", "[Verse 1]")
    ears = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=4, download_root=str(HERE.parent / "models"))
    results, n = [], int(0.03 * rate)
    cut = lambda a, x, y=None: a[int(x * rate): int(y * rate) + n if y else None]  # noqa: E731
    gap, heads = BORROW[1] - BORROW[0], {}
    for base in ("02", "09"):
        take, _ = sf.read(OUT / f"take_{base}.flac", always_2d=True)
        heads[base] = cut(take, 0, END_CHORUS)
        second_half = join([cut(song, *BORROW), cut(take, SECOND_COUPLET)], rate)
        sf.write(OUT / f"half_{base}.flac", second_half, rate)
        length = len(second_half) / rate
    for i, (base, seed, strength) in enumerate(TAKES, 1):
        dest, half = OUT / f"couplet_{i:02}.flac", OUT / f"couplet_{i:02}_half.flac"
        details, took = repaint(OUT / f"half_{base}.flac", half, 0, gap - 0.1, STYLE, lyrics, seed, 85, "D minor", "balanced", strength, round(length, 1))
        new, _ = sf.read(half, always_2d=True)
        sf.write(dest, join([heads[base], new], rate), rate)
        dest.with_suffix(".lyrics.json").write_text(json.dumps(details), encoding="utf-8")
        audio, rate = sf.read(dest, dtype="float32", always_2d=True)
        part = librosa.resample(audio[int(33 * rate): int(57 * rate)].mean(axis=1), orig_sr=rate, target_sr=16000, res_type="soxr_mq")
        heard = " ".join(s.text.strip() for s in ears.transcribe(part, condition_on_previous_text=False, beam_size=5)[0])
        said, want = re.findall(r"[a-z']+", heard.lower()), COUPLET.lower().split()
        results.append({"take": i, "base": base, "seed": seed, "strength": strength, "words_right": round(sum(w in said for w in want) / len(want), 2), "heard": heard})
        print(json.dumps(results[-1]), f"{took}s", flush=True)
    (OUT / "results_couplet.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
