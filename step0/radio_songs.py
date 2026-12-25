"""Full-length radio songs in the newer genres, using the app's own prompts and lyrics.

Run with ACE-Step's Python, then open step0/output/benchmark/radio/listen.html:

    ..\\ACE-Step-1.5\\.venv\\Scripts\\python step0\\radio_songs.py
"""
import html
import json
import sys

from benchmark import HERE, OUT, ROOT, Server, generate

sys.path.insert(0, str(ROOT))
from app.genres import GENRES  # noqa: E402
from app.lyrics import fit, load, natural_length  # noqa: E402
from app.models import StatePatch, StationState  # noqa: E402
from app.prompts import style_prompt  # noqa: E402
from app.state import apply_patch  # noqa: E402

# name, genre, song, seconds, seed, wording to use instead of the app's own
SONGS = [
    ("pop_short", "pop", "Turn It Up for Me", 75, 301, None),
    ("chill_rap", "chill rap", "Slow Elevator", 135, 302, None),
    ("dnb_a", "drum and bass", "Carry Me Over", 135, 303, None),
    ("dnb_b", "drum and bass", "Carry Me Over", 135, 303,
     "liquid funk, atmospheric 174 BPM drum & bass, silky rolling breaks, warm Rhodes chords, gliding sub bass, "
     "dreamy female vocal, spacious, emotional, late night drive"),
    ("rock", "rock", "Last Exit Open", 150, 304, None),
    ("metal", "metal", "Teeth of the Storm", 150, 305, None),
    ("afrobeats", "afrobeats", "Sun on My Side", 135, 306, None),
    ("leftovers_full", "r&b", "Who Ate My Leftovers", 120, 307, None),
]

def make(folder_name, songs, extra=None):
    folder = OUT / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    lyrics = {s.title: s.text for where in (HERE / "lyrics" / "radio", "comedy", "radio") for s in load(where)}
    rows, cards = [], []
    server = Server("lm", "int8", "off")
    try:
        for name, genre, title, seconds, seed, wording in songs:
            seconds = seconds or natural_length(lyrics[title])
            state = apply_patch(StationState(), StatePatch(genre=genre))[0]
            clip = {"id": name, "seconds": seconds, "bpm": GENRES[genre].bpm, "key": GENRES[genre].key, "seed": seed,
                    "prompt": wording or style_prompt(state), "lyrics": fit(lyrics[title], seconds)}
            row = generate(server, clip, True, folder / f"{name}.flac")
            rows.append(row)
            problem = row.get("error") or ", ".join(row.get("problems", []))
            cards.append(f"<section><h2>{html.escape(f'{name}: {title}')}</h2><p>{html.escape(clip['prompt'])}</p>"
                         f'<audio controls preload="none" src="{name}.flac"></audio>'
                         f"<p><small>{seconds}s, {clip['bpm']} BPM asked for, {row['gen_s']}s to generate {html.escape(problem)}</small></p>"
                         f"<details><summary>Lyrics</summary><pre>{html.escape(clip['lyrics'])}</pre></details></section>")
        if extra:
            cards += extra(server, folder, rows)
    finally:
        server.stop()
    (folder / "results.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (folder / "listen.html").write_text("""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Radio songs</title><style>
body{font:16px system-ui;max-width:800px;margin:2rem auto;padding:0 1rem;background:#1c1612;color:#f1e4cf}
section{border-top:1px solid #5a4636;padding:1rem 0}h2{margin:0;font-size:1.1rem}audio{width:100%}small{color:#c9b191}
</style><h1>Radio songs</h1>""" + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>""", encoding="utf-8")


if __name__ == "__main__":
    make("radio", SONGS)
