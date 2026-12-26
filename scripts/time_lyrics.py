"""Work out when each line is sung in the songs that come with the radio.

    .venv/Scripts/python scripts/time_lyrics.py

Listens to the voice alone (the song minus its band) with Whisper on the CPU, then lines what it
heard up with the real words. Run after make_assets.py. New songs don't need this: the music
server times their lyrics itself.
"""
import difflib
import json
import re
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.ears import Ears  # noqa: E402
from app.lyrics import fit  # noqa: E402

ASSETS, WORDS = ROOT / "assets", ROOT / "step0" / "lyrics"
SONGS = {"leftovers": "13_leftovers", "pop_short": "radio/turn_it_up_for_me", "chill_rap": "radio/slow_elevator", "dnb_a": "radio/carry_me_over",
         "dnb_b": "radio/carry_me_over", "rock": "radio/last_exit_open", "metal": "radio/teeth_of_the_storm", "afrobeats": "radio/sun_on_my_side"}


def simple(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def heard_words(name: str, model) -> list[tuple[str, float, float]]:
    song, rate = sf.read(ASSETS / f"fallback/{name}.mp3", always_2d=True, dtype="float32")
    band, _ = sf.read(ASSETS / f"fallback/{name}.band.ogg", always_2d=True, dtype="float32")
    n = min(len(song), len(band))
    voice = librosa.resample((song[:n] - band[:n]).mean(1), orig_sr=rate, target_sr=16_000)
    parts, _ = model.transcribe(voice / max(0.1, np.abs(voice).max()), language="en", word_timestamps=True, condition_on_previous_text=False)
    return [(simple(w.word), w.start, w.end) for p in parts for w in p.words if simple(w.word)]


def line_up(lines: list[str], heard: list[tuple[str, float, float]]) -> list[dict]:
    """The time of each line, from the words in it that were recognised. Lines nobody heard go in between."""
    words = [(simple(w), i) for i, line in enumerate(lines) for w in line.split() if simple(w)]
    times: dict[int, list] = {}
    for a, b, size in difflib.SequenceMatcher(None, [w for w, _ in words], [h[0] for h in heard], autojunk=False).get_matching_blocks():
        for k in range(size):
            times.setdefault(words[a + k][1], []).append(heard[b + k][1:])
    out = [{"text": x, "start": min(t[0] for t in times[i]), "end": max(t[1] for t in times[i])} if i in times else {"text": x} for i, x in enumerate(lines)]
    known = [i for i, x in enumerate(out) if "start" in x]
    for i, x in enumerate(out):
        if "start" not in x:
            before, after = max((k for k in known if k < i), default=None), min((k for k in known if k > i), default=None)
            if before is None or after is None:
                x["start"] = None  # before or after everything recognised: perhaps never sung
                continue
            a, b = out[before]["end"], out[after]["start"]
            step = (b - a) / (after - before)
            x["start"], x["end"] = a + step * (i - before - 1), a + step * (i - before)
    return [{**x, "start": round(x["start"], 2), "end": round(max(x["end"], x["start"] + 0.3), 2)} for x in out if x["start"] is not None]


if __name__ == "__main__":
    model, library = Ears().load(), json.loads((ASSETS / "library.json").read_text(encoding="utf-8"))
    analysis = json.loads((ASSETS / "analysis.json").read_text(encoding="utf-8"))
    for track in library["fallbacks"]:
        name = Path(track["file"]).stem
        if name not in SONGS:
            continue
        text = (WORDS / f"{SONGS[name]}.txt").read_text(encoding="utf-8").strip()
        text = "\n".join(text.splitlines()[1:]).strip() if text.startswith("#") else text
        text = text if name == "leftovers" else fit(text, track["seconds"])  # that one was sung exactly as written
        lines = [x.strip() for x in text.splitlines() if x.strip() and not x.startswith("[")]
        heard = heard_words(name, model)
        timed = line_up(lines, heard)
        track["lyrics"], analysis[track["file"]]["lyrics"] = text, timed
        print(f"{name}: {len(timed)} of {len(lines)} lines, {len(heard)} words heard", flush=True)
    (ASSETS / "library.json").write_text(json.dumps(library, indent=1), encoding="utf-8")
    (ASSETS / "analysis.json").write_text(json.dumps(analysis), encoding="utf-8")
