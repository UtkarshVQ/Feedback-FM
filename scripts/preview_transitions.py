"""Plan and render transitions between real clips, then open output/transitions/listen.html.

    .venv/Scripts/python scripts/preview_transitions.py
"""
import html
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.analysis import LyricLine, analyse  # noqa: E402
from app.audio import RATE  # noqa: E402
from app.mixdown import plain_crossfade, preview  # noqa: E402
from app.transitions import plan  # noqa: E402

CLIPS = ROOT / "step0" / "output"
OUT = CLIPS / "transitions"
# folder/clip: tempo asked for (only used to tell half-time from double-time)
SONGS = {"radio/pop_short": 116, "radio/chill_rap": 86, "radio/dnb_a": 174, "radio/dnb_b": 174, "radio/rock": 128,
         "comedy/leftovers_first_words": 84, "comedy/leftovers_new_words": 84, "comedy/metal_one_screw": 138,
         "comedy/rap_unexpected_item": 86, "comedy/dnb_pigeon": 174, "comedy/disco_gym": 118, "comedy/afrobeats_mute": 104,
         "comedy/rock_reply_all": 128}

# old song, new song, and for a correction: how far into the old song the listener asked
PAIRS = [("comedy/disco_gym", "comedy/metal_one_screw", None), ("comedy/afrobeats_mute", "comedy/dnb_pigeon", 30),
         ("comedy/metal_one_screw", "comedy/leftovers_first_words", 40), ("radio/pop_short", "radio/rock", None),
         ("radio/rock", "radio/chill_rap", 70), ("radio/dnb_a", "radio/dnb_b", None)]


def load(item):
    name, bpm = item
    audio, _ = sf.read(CLIPS / f"{name}.flac", always_2d=True)
    data = json.loads((CLIPS / f"{name}.lyrics.json").read_text(encoding="utf-8"))
    return name, (audio, analyse(audio, bpm, True, [LyricLine(**x) for x in data["lines"]], data["vocal_db"]))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        songs = dict(pool.map(load, SONGS.items()))
    plans = {(a, b): plan(songs[a][1], songs[b][1]) for a, b in permutations(songs, 2)}
    counts = {}
    for t in plans.values():
        reason = t.kind if t.kind == "blend" else f"{t.kind}: {t.why.split(' (')[0]}"
        counts[reason] = counts.get(reason, 0) + 1
    print(counts)

    chosen = [(a, b, plan(songs[a][1], songs[b][1], big_change=after is not None, leave_after=after)) for a, b, after in PAIRS]

    cards = []
    for i, (a, b, t) in enumerate(chosen, 1):
        (x, xa), (y, ya) = songs[a], songs[b]
        sf.write(OUT / f"{i}.flac", preview(x, xa, y, ya, t), RATE)
        sf.write(OUT / f"{i}_plain.flac", plain_crossfade(x, xa, y, ya), RATE)
        title = f"{i}. {a.split('/')[1]} to {b.split('/')[1]}"
        print(title, t.model_dump())
        cards.append(f"<section><h2>{html.escape(title)}</h2><p>{t.kind}: {html.escape(t.why)}</p>"
                     f'Ours<audio controls preload="none" src="{i}.flac"></audio>'
                     f'Plain 4-second crossfade<audio controls preload="none" src="{i}_plain.flac"></audio></section>')
    (OUT / "listen.html").write_text("""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Transitions</title><style>
body{font:16px system-ui;max-width:800px;margin:2rem auto;padding:0 1rem;background:#1c1612;color:#f1e4cf}
section{border-top:1px solid #5a4636;padding:1rem 0}h2{margin:0;font-size:1.1rem}audio{width:100%;margin:.3rem 0 .8rem}
</style><h1>Transitions</h1><p>Each clip is about 15 seconds of the old song, the change, then 15 seconds of the new one.</p>"""
                                      + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>""", encoding="utf-8")
