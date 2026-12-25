"""Regular radio songs with plainer lyrics, and the original Leftovers made longer.

    ..\\ACE-Step-1.5\\.venv\\Scripts\\python step0\\new_songs.py
"""
import json
import time
import urllib.parse
from pathlib import Path

import requests
import soundfile as sf
from benchmark import BASE, HERE, OUT, call
from comedy_songs import OLD_WORDS
from radio_songs import make

SONGS = [
    ("pop_jacket", "pop", "Your Jacket", None, 601, None),
    ("rap_slow_week", "chill rap", "Slow Week", None, 602, None),
    ("dnb_ring_me_1", "drum and bass", "Ring Me Back", None, 603, None),
    ("dnb_ring_me_2", "drum and bass", "Ring Me Back", None, 604, None),
    ("rock_moved_out", "rock", "Moved Out Tuesday", None, 605, None),
    ("metal_not_your_dog", "metal", "Not Your Dog", None, 606, None),
    ("afrobeats_text_me", "afrobeats", "Text Me When You Land", None, 607, None),
    ("indie_wedding", "indie rock", "Your Cousin's Wedding", None, 608, None),
]
KEEP_S = 37.7  # the bar line after the original's last word
TOTAL_S = 82


def extend_leftovers(server, folder, rows):
    """ACE-Step keeps the start untouched and plays on from there."""
    source = folder / "leftovers_start.wav"
    audio, rate = sf.read(OUT / "lm_int8_offload-off" / "13_leftovers.flac", always_2d=True)
    sf.write(source, audio[: int(KEEP_S * rate)], rate)
    lyrics = (HERE / "lyrics" / "leftovers_extended.txt").read_text(encoding="utf-8")
    cards = []
    for i, (seed, mode) in enumerate([(113, "aggressive"), (701, "aggressive"), (702, "aggressive"), (113, "balanced")], 1):
        start = time.time()
        with open(source, "rb") as f:
            task = requests.post(BASE + "/release_task", files={"src_audio": ("start.wav", f, "audio/wav")}, timeout=60, data={
                "task_type": "repaint", "repainting_start": KEEP_S - 0.4, "repainting_end": TOTAL_S, "chunk_mask_mode": "explicit",
                "repaint_mode": mode, "prompt": OLD_WORDS, "lyrics": lyrics, "vocal_language": "en", "audio_duration": TOTAL_S,
                "bpm": 84, "key_scale": "D minor", "time_signature": "4", "thinking": "false", "use_cot_caption": "false",
                "use_cot_language": "false", "inference_steps": 8, "batch_size": 1, "audio_format": "flac",
                "use_random_seed": "false", "seed": seed}).json()["data"]["task_id"]
        while (res := call("/query_result", {"task_id_list": [task]})["data"][0])["status"] == 0 and time.time() - start < 200:
            time.sleep(0.3)
        items = json.loads(res["result"] or "[]")
        if res["status"] != 1 or not items or not items[0].get("file"):
            print("leftovers", i, "failed", str(res)[:500], flush=True)
            continue
        served = urllib.parse.parse_qs(urllib.parse.urlparse(items[0]["file"]).query)["path"][0]
        dest = folder / f"leftovers_longer_{i}.flac"
        dest.write_bytes(requests.get(BASE + items[0]["file"], timeout=60).content)
        dest.with_suffix(".lyrics.json").write_text(json.dumps(call("/radio/song?" + urllib.parse.urlencode({"path": served}))), encoding="utf-8")
        if "acestep" in served.lower() and Path(served).suffix == ".flac":
            Path(served).unlink(missing_ok=True)
        print(f"leftovers {i}: {time.time() - start:.1f}s, {sf.info(dest).duration:.1f}s long", flush=True)
        cards.append(f'<section><h2>leftovers_longer_{i}</h2><p>The original recording, continued from 0:37</p>'
                     f'<audio controls preload="none" src="{dest.name}"></audio></section>')
    return cards


if __name__ == "__main__":
    make("new", SONGS, extend_leftovers)
