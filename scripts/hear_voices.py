"""Hear the RJs: open step0/output/voices/listen.html afterwards.

    .venv/Scripts/python scripts/hear_voices.py
    .venv/Scripts/python scripts/hear_voices.py --learn luna sample.wav    # give Luna another voice (about ten seconds of clear speech)

Uses Gemini to write the talk segments if there is a key in .env.
"""
import argparse
import asyncio
import html
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.audio import RATE  # noqa: E402
from app.config import best_available, load_env, load_providers  # noqa: E402
from app.hosts import HOSTS  # noqa: E402
from app.library import Library  # noqa: E402
from app.models import Context, StationState  # noqa: E402
from app.providers import chatterbox  # noqa: E402
from app.station import TALK_IN_S, TALK_LINE_GAP_S, TALK_OUT_S  # noqa: E402
from app.transitions import plan_talk  # noqa: E402
from app import glide  # noqa: E402

OUT = ROOT / "step0" / "output" / "voices"
REPLIES = {"rakim": "Slower. Fine. I'll tell the drummer, he'll be thrilled. [chuckle] He won't.",
           "luna": "Oh, slower! Okay, yes, I can do slower. I can't, but the band can. [laugh] Give me a minute."}
SEGMENTS = [("rakim_talks", ["rakim"], "Turn It Up for Me", "Slow Elevator"), ("luna_talks", ["luna"], "Slow Elevator", "Last Exit Open"),
            ("both_talk", ["rakim", "luna"], "Sun on My Side", "Turn It Up for Me")]


def learn(name: str, sample: Path) -> None:
    from huggingface_hub import hf_hub_download
    for end in (".onnx", ".onnx_data"):
        hf_hub_download("ResembleAI/chatterbox-turbo-ONNX", f"onnx/{chatterbox.LISTEN}{end}", local_dir=chatterbox.MODELS)
    audio, rate = sf.read(sample, always_2d=True)
    audio = librosa.resample(audio.mean(axis=1), orig_sr=rate, target_sr=24000)[:240_000]
    np.savez(chatterbox.VOICES / f"{name}.npz", **chatterbox.learn_voice(audio))
    print(f"{name} has a new voice. The ready-made {name}_quick_*.wav sounds are still the old one: delete or replace them.")


async def segment(providers, library, name: str, hosts: list[str], last: str, following: str, seed: int) -> str:
    """The end of one song, the talk, and the start of the next, as the radio would play it."""
    old, new = (next(s for s in library.fallbacks if s.title == t) for t in (last, following))
    context = Context(hosts=[(HOSTS[h].name, HOSTS[h].style, HOSTS[h].about) for h in hosts], playing=last, queue=[following])
    lines = await providers.language.talk("break", StationState(), [f"just played: {last}", f"next: {following} ({new.genre})"], seed, context)
    voices = []
    for x in lines:
        voices.append(await providers.speech.speak(x.text, OUT, HOSTS[x.host.lower()]))
    a, b = library.analysis[old.file], library.analysis[new.file]
    out_at = plan_talk(a, b).out_at
    length = TALK_IN_S + sum(v.seconds + TALK_LINE_GAP_S for v in voices) + TALK_OUT_S
    song, band, following_song = (sf.read(p, always_2d=True)[0] for p in (old.path, old.band or old.path, new.path))
    music = glide.bed(song, band, a, out_at, length)
    at = TALK_IN_S
    for v in voices:
        voice, rate = sf.read(v.path)
        voice = librosa.resample(voice, orig_sr=rate, target_sr=RATE)
        i = int(at * RATE)
        music[i: i + len(voice)] += voice[: len(music) - i, None] * 1.0
        at += v.seconds + TALK_LINE_GAP_S
        v.path.unlink()
    before, start = song[int((out_at - 10) * RATE): int(out_at * RATE)] * a.gain, int(b.start * RATE)
    after = following_song[start: start + 10 * RATE] * b.gain * np.linspace(1, 0, 10 * RATE)[:, None] ** 0.3
    sf.write(OUT / f"{name}.flac", np.concatenate([before, music, after]).clip(-1, 1), RATE)
    words = "<br>".join(f"{html.escape(x.host)}: {html.escape(x.text)}" for x in lines)
    print(name, f"{length:.0f}s", *(f"\n   {x.host}: {x.text}" for x in lines), flush=True)
    return f'<h2>{" and ".join(HOSTS[h].name for h in hosts)}, between {last} and {following}</h2><audio controls preload="none" src="{name}.flac"></audio><p>{words}</p>'


async def main():
    load_env()
    best_available()
    OUT.mkdir(parents=True, exist_ok=True)
    providers, library = load_providers(), Library()
    cards = [await segment(providers, library, *s, seed) for seed, s in enumerate(SEGMENTS, 3)]
    for host, text in REPLIES.items():
        speech = await providers.speech.speak(text, OUT, HOSTS[host])
        speech.path.replace(OUT / f"{host}_replies.wav")
        cards.append(f'<h2>{HOSTS[host].name} answers "make it slower"</h2><audio controls preload="none" src="{host}_replies.wav"></audio><p>{html.escape(speech.text)}</p>')
    (OUT / "listen.html").write_text("""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>The RJs</title><style>
body{font:16px/1.5 system-ui;max-width:800px;margin:2rem auto;padding:0 1rem;background:#1c1612;color:#f1e4cf}audio{width:100%}h2{font-size:1.1rem;margin:2rem 0 .5rem}
</style><h1>The RJs</h1>""" + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>""", encoding="utf-8")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--learn", nargs=2, metavar=("HOST", "SAMPLE"))
    args = ap.parse_args()
    if args.learn:
        learn(args.learn[0], Path(args.learn[1]))
    else:
        asyncio.run(main())
