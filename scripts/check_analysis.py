"""Measure every real clip on this machine and compare with what was asked for."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "step0" / "output"


def one(job):
    from app.analysis import LyricLine, analyse
    path, bpm, key, vocals = job
    audio, _ = sf.read(path, always_2d=True)
    timing = path.with_suffix(".lyrics.json")
    data = json.loads(timing.read_text(encoding="utf-8")) if timing.exists() else {}
    a = analyse(audio, bpm, vocals, [LyricLine(**x) for x in data.get("lines", [])], data.get("vocal_db"))
    return (f"{path.parent.name[:8]:9}{path.stem:24}{bpm:4}->{a.bpm:6.1f} ({a.bpm_confidence:.2f}) {key:9}->{a.key:9}({a.key_confidence:.2f}) "
            f"loop {a.looping:.2f} {a.loudness_lufs:6.1f} LUFS x{a.gain:.2f}  {a.start:.1f}-{a.end:.1f}  sung? {a.vocal_confidence:.2f} gaps "
            + " ".join(f"{x:.0f}-{y:.0f}" for x, y in a.gaps(2)))


if __name__ == "__main__":
    from app.genres import GENRES
    jobs = [(OUT / "lm_int8_offload-off" / f"{p['id']}.flac", p["bpm"], p["key"], "lyrics_file" in p)
            for p in json.loads((ROOT / "step0" / "prompts.json").read_text(encoding="utf-8"))]
    songs = {"pop_short": "pop", "chill_rap": "chill rap", "dnb_a": "drum and bass", "dnb_b": "drum and bass", "rock": "rock",
             "metal": "metal", "afrobeats": "afrobeats", "leftovers_full": "r&b"}
    jobs += [(OUT / "radio" / f"{n}.flac", GENRES[g].bpm, GENRES[g].key, True) for n, g in songs.items()]
    more = {"leftovers_first_words": "r&b", "leftovers_new_words": "r&b", "leftovers_short": "r&b", "metal_one_screw": "metal",
            "rap_unexpected_item": "chill rap", "dnb_pigeon": "drum and bass", "disco_gym": "disco", "afrobeats_mute": "afrobeats",
            "rock_reply_all": "rock"}
    jobs += [(OUT / "comedy" / f"{n}.flac", GENRES[g].bpm, GENRES[g].key, True) for n, g in more.items()]
    with ProcessPoolExecutor(4) as pool:
        for line in pool.map(one, [j for j in jobs if j[0].exists()]):
            print(line, flush=True)
