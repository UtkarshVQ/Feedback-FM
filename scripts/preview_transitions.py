"""Plan and render transitions between real clips, then open output/transitions/listen.html.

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
# folder/clip: tempo asked for (only used to tell half-time from double-time)
SONGS = {"radio/pop_short": 116, "radio/chill_rap": 86, "radio/dnb_a": 174, "radio/dnb_b": 174, "radio/rock": 128, "radio/afrobeats": 104,
         "comedy/metal_one_screw": 138, "comedy/dnb_pigeon": 174, "comedy/disco_gym": 118, "comedy/afrobeats_mute": 104,
         "lm_int8_offload-off/13_leftovers": 84}

# old song, new song, and for a correction: how far into the old song the listener asked
PAIRS = [("comedy/disco_gym", "comedy/metal_one_screw", None), ("comedy/afrobeats_mute", "comedy/dnb_pigeon", 30),
         ("comedy/metal_one_screw", "lm_int8_offload-off/13_leftovers", 40), ("radio/pop_short", "radio/rock", None),
         ("radio/rock", "radio/chill_rap", 70), ("radio/dnb_a", "radio/dnb_b", None), ("radio/chill_rap", "radio/afrobeats", None),
         ("radio/afrobeats", "radio/pop_short", None)]


def load(item):
    name, bpm = item
    audio, _ = sf.read(CLIPS / f"{name}.flac", always_2d=True)
    band, _ = sf.read(CLIPS / "bands" / f"{Path(name).name}.flac", always_2d=True)
    timing = CLIPS / f"{name}.lyrics.json"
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
        sf.write(OUT / f"{i}_plain.flac", plain_crossfade(x, xa, y, ya).clip(-1, 1), RATE)
        title = f"{i}. {Path(a).name} to {Path(b).name}"
        print(title, t.model_dump(), flush=True)
        return (f"<section><h2>{html.escape(title)}</h2><p>{html.escape(t.why)}</p>"
                f'Glide<audio controls preload="none" src="{i}.flac"></audio>'
                f'Plain 4-second crossfade<audio controls preload="none" src="{i}_plain.flac"></audio></section>')

    with ThreadPoolExecutor(3) as pool:
        cards = list(pool.map(make, enumerate(PAIRS, 1)))
    (OUT / "listen.html").write_text("""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Transitions</title><style>
body{font:16px system-ui;max-width:800px;margin:2rem auto;padding:0 1rem;background:#1c1612;color:#f1e4cf}
section{border-top:1px solid #5a4636;padding:1rem 0}h2{margin:0;font-size:1.1rem}audio{width:100%;margin:.3rem 0 .8rem}
</style><h1>Transitions</h1><p>Each clip is 14 seconds of the old song, the glide (about 16 seconds), then 14 seconds of the new one.</p>"""
                                      + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>""", encoding="utf-8")
