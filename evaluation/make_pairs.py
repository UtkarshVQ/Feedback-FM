"""Make the songs for the blind test: 12 requests, each as a song made with it and one without.

    .venv/Scripts/python evaluation/make_pairs.py            # about 10 minutes; needs the music server on port 8001
    .venv/Scripts/python evaluation/make_pairs.py --music http://127.0.0.1:8002

Then start the radio and open http://127.0.0.1:8000/blind.html. Carries on where it left off if it is stopped.
To do the test again with new songs, move data/pairs somewhere else first.
Both songs of a pair have the same words, length and random seed, so the request is the only difference.
"""
import argparse
import asyncio
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.arrange import arrange  # noqa: E402
from app import config  # noqa: E402
from app.genres import GENRES  # noqa: E402
from app.lyrics import fit  # noqa: E402
from app.models import SongRequest, StatePatch, StationState, StationType  # noqa: E402
from app.providers.acestep import AceStep  # noqa: E402
from app.providers.mock_language import MockLanguage  # noqa: E402
from app.state import apply_patch  # noqa: E402
from app.station import finish  # noqa: E402
from app.taste import Taste  # noqa: E402

SECONDS, OUT = 72, config.DATA / "pairs"
REQUESTS = [  # (kind, genre to start from, what was asked for, what that changes)
    ("instrument", "r&b", "put a saxophone up front", dict(lead="saxophone")),
    ("instrument", "indie rock", "accordion as the lead instrument", dict(lead="accordion")),
    ("instrument", "country", "banjo up front", dict(lead="banjo")),
    ("instrument", "pop", "add a trumpet", dict(add_instruments=["trumpet"])),
    ("instrument", "chill rap", "bring in some strings", dict(add_instruments=["strings"])),
    ("singer", "disco", "have a man sing it", dict(singer="man")),
    ("singer", "metal", "get a woman to sing it", dict(singer="woman")),
    ("singer", "soul", "make it a choir", dict(singer="choir")),
    ("tempo", "synthwave", "much faster", dict(tempo_factor=1.4)),
    ("tempo", "pop", "really slow it down", dict(tempo_factor=0.65)),
    ("mood", "funk", "darker and moodier", dict(add_moods=["dark"], sound="dark, brooding, minor key, sparse")),
    ("mood", "rock", "gentle and dreamy", dict(add_moods=["dreamy", "calm"], sound="soft, floating, clean guitars with long reverb")),
]


async def main(url: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    music, words = AceStep(url), MockLanguage()
    card = OUT / "pairs.json"
    pairs = json.loads(card.read_text(encoding="utf-8")) if card.exists() else []
    for n, (kind, genre, request, change) in enumerate(REQUESTS):
        id_ = f"pair{n + 1:02d}"
        if any(p["id"] == id_ for p in pairs):
            continue
        g = GENRES[genre]
        plain = StationState(genre=genre, bpm=g.bpm, key=g.key, moods=tuple(g.moods), instruments=tuple(g.instruments), station_type=StationType.vocal)
        asked = apply_patch(plain, StatePatch(**change))[0]
        song_words = await words.write_lyrics(plain, SECONDS, 100 + n)
        song_words = song_words.model_copy(update={"text": fit(song_words.text, SECONDS - config.SOLO_S)})
        which, began = random.choice("ab"), time.perf_counter()
        for name, state in ((which, asked), ("b" if which == "a" else "a", plain)):
            song = await music.generate(SongRequest(state=state, seconds=SECONDS, seed=1000 + n, lyrics=song_words, arrangement=arrange(state, Taste(), random.Random(n))), OUT)
            finish(song, state, state, song_words, 0)
            song.path.replace(OUT / f"{id_}_{name}.flac")
            if song.band:
                song.band.unlink(missing_ok=True)
        pairs.append({"id": id_, "kind": kind, "genre": genre, "request": request, "asked": which})
        card.write_text(json.dumps(pairs, indent=1), encoding="utf-8")
        print(f"{n + 1} of {len(REQUESTS)}: {genre}, {request} ({time.perf_counter() - began:.0f}s)", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--music", default="http://127.0.0.1:8001")
    asyncio.run(main(ap.parse_args().music))
