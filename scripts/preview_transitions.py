"""Plan and render transitions between real clips, then open step0/output/transitions/listen.html.

    .venv/Scripts/python scripts/preview_transitions.py
"""
import html
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.analysis import LyricLine, analyse  # noqa: E402
from app.audio import RATE  # noqa: E402
from app.glide import plain_crossfade, preview  # noqa: E402
from app.transitions import plan  # noqa: E402

CLIPS = ROOT / "step0" / "output"
OUT = CLIPS / "transitions"
# clip in step0/output/songs: tempo asked for (only used to tell half-time from double-time)
SONGS = {"pop_short": 116, "chill_rap": 86, "dnb_a": 174, "rock": 128, "afrobeats": 104, "leftovers": 84, "comedy_metal_one_screw": 138, "comedy_disco_gym": 118}

# old song, new song, and for a correction: how far into the old song the listener asked
PAIRS = [("pop_short", "rock", None), ("chill_rap", "afrobeats", None), ("chill_rap", "dnb_a", None),
         ("comedy_disco_gym", "comedy_metal_one_screw", None), ("rock", "leftovers", 70), ("afrobeats", "pop_short", None)]


def load(item):
    name, bpm = item
    audio, _ = sf.read(CLIPS / "songs" / f"{name}.flac", always_2d=True)
    band, _ = sf.read(CLIPS / "stems" / f"{name}.flac", always_2d=True)
    timing = CLIPS / "songs" / f"{name}.lyrics.json"
    data = json.loads(timing.read_text(encoding="utf-8")) if timing.exists() else {"lines": [], "vocal_db": None}
    return name, (audio, band, analyse(audio, bpm, True, [LyricLine(**x) for x in data["lines"]], data["vocal_db"]))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        songs = dict(pool.map(load, SONGS.items()))
    def make(job):
        i, (a, b, after) = job
        (x, xb, xa), (y, yb, ya) = songs[a], songs[b]
        t = plan(xa, ya, leave_after=after)
        sf.write(OUT / f"{i}.flac", preview(x, xb, xa, y, yb, ya, t).clip(-1, 1), RATE)
        sf.write(OUT / f"{i}_crossfade.flac", plain_crossfade(x, xa, y, ya).clip(-1, 1), RATE)
        title = f"{i}. {a} to {b}"
        print(title, t.model_dump(), flush=True)
        return (f"<section><h2>{html.escape(title)}</h2><p>{html.escape(t.why)}</p>"
                f'AI blend<audio controls preload="none" src="{i}.flac"></audio>'
                f'Crossfade<audio controls preload="none" src="{i}_crossfade.flac"></audio></section>')

    with ThreadPoolExecutor(3) as pool:
        cards = list(pool.map(make, enumerate(PAIRS, 1)))
    (OUT / "listen.html").write_text("""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Transitions</title><style>
body{font:16px system-ui;max-width:800px;margin:2rem auto;padding:0 1rem;background:#1c1612;color:#f1e4cf}
section{border-top:1px solid #5a4636;padding:1rem 0}h2{margin:0;font-size:1.1rem}audio{width:100%;margin:.3rem 0 .8rem}
</style><h1>Transitions</h1><p>Each clip is 14 seconds of the old song, the blend (about 16 seconds), then 14 seconds of the new one.</p>"""
                                      + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>""", encoding="utf-8")
