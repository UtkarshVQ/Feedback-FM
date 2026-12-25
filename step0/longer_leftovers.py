"""The original Leftovers with a real second verse, ending the way the original does.

The recording is played twice. The second chorus and ending are the original's own;
only the join and the second verse are re-sung, guided by the first verse.

    .venv\\Scripts\\python step0\\longer_leftovers.py     (with the radio's music server running)
"""
import json
import re
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel
from repaint import repaint

HERE = Path(__file__).resolve().parent
OUT = HERE / "output" / "leftovers2"
STYLE = ("slow jam R&B comedy song, smooth soulful male vocal, warm electric piano, finger snaps, deep bass, "
         "overly serious and dramatic")
JOIN_S = 36.27         # the repeat starts here, so its bars follow on from the first time. One bar earlier
                       # squeezed out the first two lines of the new verse
FROM_S, TO_S = 29.9, JOIN_S + 17.6  # last line of the first chorus, to the end of the second verse
VERSE = "I set a camera by the door I dusted flour on the floor I found the footprints small and neat They matched my feet"
TAKES = [(seed, "balanced", strength) for strength in (0.6, 0.8) for seed in (811, 812, 815)]  # seed 113 only sang the chorus again


def words(text):
    return re.findall(r"[a-z']+", text.lower())


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    song, rate = sf.read(HERE / "output" / "lm_int8_offload-off" / "13_leftovers.flac", always_2d=True)
    song = song[: int(41.2 * rate)]
    n, x = int(0.03 * rate), np.linspace(0, 1, int(0.03 * rate))[:, None]
    first = song[: int(JOIN_S * rate) + n].copy()
    first[-n:] = first[-n:] * (1 - x) + song[:n] * x
    sf.write(OUT / "twice.flac", np.concatenate([first, song[n:]]), rate)
    lyrics = (HERE / "lyrics" / "leftovers_extended.txt").read_text(encoding="utf-8").replace("sauce on my sleeve", "sauce on your sleeve")
    ears = WhisperModel("small.en", device="cpu", compute_type="int8", cpu_threads=6, download_root=str(HERE.parent / "models"))
    results = []
    for i, (seed, mode, strength) in enumerate(TAKES, 1):
        dest = OUT / f"late_{i:02}.flac"
        details, took = repaint(OUT / "twice.flac", dest, FROM_S, TO_S, STYLE, lyrics, seed, 85, "D minor", mode, strength, round(JOIN_S + 41.2, 1))
        dest.with_suffix(".lyrics.json").write_text(json.dumps(details), encoding="utf-8")
        audio, rate = sf.read(dest, dtype="float32", always_2d=True)
        part = librosa.resample(audio[int(34 * rate): int(56 * rate)].mean(axis=1), orig_sr=rate, target_sr=16000, res_type="soxr_mq")
        heard = " ".join(s.text for s in ears.transcribe(part, condition_on_previous_text=False)[0])
        want = words(VERSE)
        hits = sum(w in words(heard) for w in want) / len(want)
        # Loudness through the join: the old version stopped dead here
        level = [round(20 * np.log10(np.sqrt((audio[int(s * rate): int((s + 1) * rate)] ** 2).mean()) + 1e-9)) for s in range(28, 58, 2)]
        results.append({"take": i, "seed": seed, "mode": mode, "strength": strength, "words_right": round(hits, 2), "heard": heard, "level": level})
        print(json.dumps(results[-1]), f"{took}s", flush=True)
    (OUT / "results_late.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    sys.exit(0)
