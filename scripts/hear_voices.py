"""Samples of voices for Rakim and Luna. Open step0/output/voices/listen.html, then put the ones
you like in app/hosts.py.

    .venv/Scripts/python scripts/hear_voices.py
"""
import asyncio
import html
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.providers.kokoro import Kokoro  # noqa: E402

OUT = ROOT / "step0" / "output" / "voices"
DRY = ("That was Slow Elevator. About ten seconds longer than it needed to be. The coffee machine is broken again, "
       "so here's something faster to keep us both awake.")
LIVELY = ("Oh, that one gets me every single time! Okay, you asked for faster, and I was already reaching for the button. "
          "Turn it up, this is Sun on My Side!")
VOICES = {"Rakim": (DRY, 1.0, ["am_michael", "am_fenrir", "am_puck", "am_onyx", "bm_george", "bm_fable"]),
          "Luna": (LIVELY, 1.1, ["af_heart", "af_bella", "af_nicole", "af_nova", "bf_emma"])}


async def main():
    voice, cards = Kokoro(), []
    for host, (text, speed, names) in VOICES.items():
        cards.append(f"<h2>{host}</h2><p>{html.escape(text)}</p>")
        for name in names:
            start = time.perf_counter()
            speech = await voice.speak(text, OUT, name, speed)
            print(f"{host} {name}: {speech.seconds:.1f}s of speech in {time.perf_counter() - start:.1f}s", flush=True)
            speech.path.replace(OUT / f"{name}.wav")
            cards.append(f'<p>{name}<br><audio controls preload="none" src="{name}.wav"></audio></p>')
    (OUT / "listen.html").write_text("""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>RJ voices</title><style>
body{font:16px system-ui;max-width:800px;margin:2rem auto;padding:0 1rem;background:#1c1612;color:#f1e4cf}audio{width:100%}
</style><h1>RJ voices</h1>""" + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>""", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
