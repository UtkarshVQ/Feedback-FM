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
from app.library import Library  # noqa: E402
from app.mixdown import plain_crossfade, preview  # noqa: E402
from app.transitions import plan  # noqa: E402

CLIPS = ROOT / "step0" / "output"
OUT = CLIPS / "transitions"
# folder/clip: tempo asked for (only used to tell half-time from double-time)
SONGS = {"radio/pop_short": 116, "radio/chill_rap": 86, "radio/dnb_a": 174, "radio/dnb_b": 174, "radio/rock": 128,
         "comedy/leftovers_first_words": 84, "comedy/leftovers_new_words": 84, "comedy/metal_one_screw": 138,
         "comedy/rap_unexpected_item": 86, "comedy/dnb_pigeon": 174, "comedy/disco_gym": 118, "comedy/afrobeats_mute": 104,
         "comedy/rock_reply_all": 128}


def load(item):
    name, bpm = item
    audio, _ = sf.read(CLIPS / f"{name}.flac", always_2d=True)
    data = json.loads((CLIPS / f"{name}.lyrics.json").read_text(encoding="utf-8"))
    return name, (audio, analyse(audio, bpm, True, [LyricLine(**x) for x in data["lines"]], data["vocal_db"]))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        songs = dict(pool.map(load, SONGS.items()))
    library = Library()
    plans = {(a, b): plan(songs[a][1], songs[b][1]) for a, b in permutations(songs, 2)}
    counts = {}
    for t in plans.values():
        reason = t.kind if t.kind == "blend" else f"{t.kind}: {t.why.split(' (')[0]}"
        counts[reason] = counts.get(reason, 0) + 1
    print(counts)

    # The longest blends between different songs, then a jingle, and two corrections made mid-song
    blends = sorted((p for p in plans if plans[p].kind == "blend"), key=lambda p: -plans[p].fade_s)
    chosen, used = [], set()
    for a, b in blends:
        if len(chosen) < 4 and a not in used and b not in used:
            chosen.append((a, b, plans[a, b], None))
            used |= {a, b}
    a, b = "comedy/disco_gym", "comedy/metal_one_screw"
    chosen.append((a, b, plans[a, b], library.jingles[0]))
    a, b = "comedy/afrobeats_mute", "comedy/dnb_pigeon"
    chosen.append((a, b, plan(songs[a][1], songs[b][1], big_change=True, leave_after=30), library.static))
    a, b = "comedy/metal_one_screw", "comedy/leftovers_first_words"
    chosen.append((a, b, plan(songs[a][1], songs[b][1], big_change=True, leave_after=40), library.static))

    cards = []
    for i, (a, b, t, effect) in enumerate(chosen, 1):
        (x, xa), (y, ya) = songs[a], songs[b]
        sf.write(OUT / f"{i}.flac", preview(x, xa, y, ya, t, sf.read(effect)[0] if effect else None), RATE)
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
