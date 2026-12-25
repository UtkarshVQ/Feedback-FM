"""Hear the RJs: open step0/output/voices/listen.html afterwards. Takes about a minute.

    .venv/Scripts/python scripts/hear_voices.py

Needs the Gemini key in .env. The page's own list of voices has a sample of each as well.
"""
import asyncio
import html
import random
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.audio import RATE  # noqa: E402
from app.bed import bed  # noqa: E402
from app.config import load_env  # noqa: E402
from app.hosts import HOSTS  # noqa: E402
from app.library import Library  # noqa: E402
from app.models import Context, StationState  # noqa: E402
from app.providers.live import RATE as VOICE_RATE  # noqa: E402
from app.providers.live import Live  # noqa: E402
from app.station import TALK_IN_S, TALK_LINE_GAP_S, TALK_OUT_S  # noqa: E402
from app.transitions import plan_talk  # noqa: E402

OUT = ROOT / "step0" / "output" / "voices"
SEGMENTS = [("rakim_talks", ["rakim"], "Turn It Up for Me", "Slow Elevator"), ("luna_talks", ["luna"], "Slow Elevator", "Last Exit Open"),
            ("both_talk", ["rakim", "luna"], "Sun on My Side", "Turn It Up for Me")]


async def segment(live: Live, library: Library, name: str, on_air: list[str], last: str, following: str, seed: int) -> str:
    """The end of one song, the talk, and the start of the next, as the radio plays it."""
    old, new = (next(s for s in library.fallbacks if s.title == t) for t in (last, following))
    cast = [HOSTS[h] for h in on_air]
    context = Context(hosts=[(h.name, h.style, h.about) for h in cast], playing=last, queue=[following])
    clips = await live.perform("break", cast, StationState(), [f"just played: {last}", f"next: {following} ({new.genre})"], random.Random(seed), context)
    a, b = library.analysis[old.file], library.analysis[new.file]
    out_at = plan_talk(a, b).out_at
    length = TALK_IN_S + sum(len(c.sound) / VOICE_RATE + TALK_LINE_GAP_S for c in clips) + TALK_OUT_S
    song, band, following_song = (sf.read(p, always_2d=True)[0] for p in (old.path, old.band or old.path, new.path))
    music, at = bed(song, band, a, out_at, length), TALK_IN_S
    for c in clips:
        voice, i = librosa.resample(c.sound, orig_sr=VOICE_RATE, target_sr=RATE), int(at * RATE)
        music[i: i + len(voice)] += voice[: len(music) - i, None]
        at += len(c.sound) / VOICE_RATE + TALK_LINE_GAP_S
    before, start = song[int((out_at - 10) * RATE): int(out_at * RATE)] * a.gain, int(b.start * RATE)
    after = following_song[start: start + 10 * RATE] * b.gain * np.linspace(1, 0, 10 * RATE)[:, None] ** 0.3
    sf.write(OUT / f"{name}.flac", np.concatenate([before, music, after]).clip(-1, 1), RATE)
    print(name, f"{length:.0f}s", *(f"\n   {c.host}: {c.text}" for c in clips), flush=True)
    words = "<br>".join(f"{html.escape(c.host)}: {html.escape(c.text)}" for c in clips)
    return f'<h2>{" and ".join(h.name for h in cast)}, between {last} and {following}</h2><audio controls preload="none" src="{name}.flac"></audio><p>{words}</p>'


async def main():
    load_env()
    OUT.mkdir(parents=True, exist_ok=True)
    live, library = Live(), Library()
    cards = await asyncio.gather(*(segment(live, library, *s, seed) for seed, s in enumerate(SEGMENTS, 3)))
    (OUT / "listen.html").write_text("""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>The RJs</title><style>
body{font:16px/1.5 system-ui;max-width:800px;margin:2rem auto;padding:0 1rem;background:#120e0b;color:#f5eadb}audio{width:100%}h2{font-size:1.1rem;margin:2rem 0 .5rem}
</style><h1>The RJs</h1>""" + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>""", encoding="utf-8")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
