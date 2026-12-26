"""Record an evening for the demo: real requests, the live RJ's answers, and the songs that came of them.

    .venv/Scripts/python scripts/record_demo.py            # about 20 minutes; needs the music server on port 8001 and a Gemini key
    .venv/Scripts/python scripts/record_demo.py --music http://127.0.0.1:8002

Writes demo/recording/ (audio and recording.json). Carries on where it left off if it is stopped; delete
the folder to start again. Then put the page together with scripts/build_demo.py. Clean mode is always on.
"""
import argparse
import asyncio
import base64
import json
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, hosts  # noqa: E402
from app.audio import RATE  # noqa: E402
from app.genres import GENRES  # noqa: E402
from app.models import StatePatch  # noqa: E402
from app.providers.base import ProviderError  # noqa: E402
from app.providers.mock_language import MockLanguage  # noqa: E402
from app.providers.live import RATE as VOICE_RATE  # noqa: E402
from app.state import apply_patch  # noqa: E402
from app.station import EVERYTHING, Playing, Station  # noqa: E402
from app.transitions import plan_talk  # noqa: E402

OUT = ROOT / "demo" / "recording"
AUDIO, CARD = OUT / "audio", OUT / "recording.json"
BASE = EVERYTHING.model_copy(update={"clean_mode": True})
# What visitors can ask, and other words that should find the same request
REQUESTS = [("something for a long drive at night", "driving car road synthwave eighties"),
            ("jazz with a saxophone up front", "sax smooth"),
            ("a country song about my cat, who hates Mondays", "kitten pet banjo"),
            ("metal, but it's about doing the washing up", "heavy dishes kitchen"),
            ("something my toddler would dance to", "kids child children happy party"),
            ("I'm falling asleep here, wake me up", "energy faster tired louder"),
            ("bossa nova with a flute, a woman singing", "brazil relaxed summer calm"),
            ("a choir singing about a lost umbrella", "gospel soul rain")]
SHELF = ["Turn It Up for Me", "Slow Elevator", "Carry Me Over", "Last Exit Open", "Teeth of the Storm", "Sun on My Side", "Who Ate My Leftovers"]


def keep(sound: np.ndarray, rate: int, name: str) -> dict:
    AUDIO.mkdir(parents=True, exist_ok=True)
    sf.write(AUDIO / f"{name}.mp3", np.clip(sound, -1, 1), rate, format="MP3", compression_level=0.45)
    return {"id": name, "url": f"/audio/{name}.mp3", "seconds": round(len(sound) / rate, 2)}


class NoStock(MockLanguage):
    """In place of the stock lyrics: a demo song is written for the request, or tried again."""
    async def write_lyrics(self, *a, **kw):
        raise ProviderError("Gemini wrote no lyrics")


class Recorder:
    def __init__(self, music: str, folder: Path):
        os.environ["ACESTEP_URL"], os.environ["MUSIC_PROVIDER"] = music, "acestep"
        config.load_env()
        config.best_available()
        self.st = Station(config.load_providers(), folder=folder, state=BASE, second_versions=False, rjs=[hosts.HOSTS["rakim"]])
        if not self.st.providers.live:
            sys.exit("The demo needs the live voice: put a Gemini key in .env.")
        self.st.backup_language = NoStock()
        self.st.songs_folder.mkdir(parents=True)
        self.tape = json.loads(CARD.read_text(encoding="utf-8")) if CARD.exists() else {"songs": [], "requests": [], "breaks": []}
        self.saved = {t.title: t for t in self.st.library.fallbacks}
        self.made = {}
        self.on(self.st._as_track(self.saved[SHELF[0]]))

    def on(self, track) -> None:
        self.st.now = Playing(track, self.st.air(), track.analysis.start)

    def write(self) -> None:
        OUT.mkdir(parents=True, exist_ok=True)
        CARD.write_text(json.dumps(self.tape, ensure_ascii=False, indent=1), encoding="utf-8")

    def song(self, track, name: str) -> str:
        """Add a song to the tape."""
        sound, rate = sf.read(track.path, always_2d=True)
        about = keep(sound, rate, name)
        self.tape["songs"].append({**track.public(), **about, "seconds": track.analysis.end, "start": track.analysis.start, "source": "new", "saved": False, "other": None})
        return name

    async def patiently(self, what, *a):
        """The free limit is counted by the minute."""
        for wait in (20, 45, 60, 0):
            try:
                return await what(*a)
            except ProviderError as e:
                print(f"  {e}. Trying again in {wait}s", flush=True)
                if not wait:
                    raise
                await asyncio.sleep(wait)

    def voices(self, clips: list[dict], name: str) -> list[dict]:
        out = []
        for i, v in enumerate(clips):
            sound, rate = sf.read(self.st.audio_file(v["id"]))
            out.append({**v, **keep(sound, rate, f"{name}_{i}")})
        return out

    async def request(self, n: int, text: str, also: str) -> None:
        st = self.st
        st.state, st.queue, st.history, st._awaited, st._intro = BASE, [], [], None, None
        st._talk.clear()
        for _ in range(4):
            self.on(st._as_track(self.saved[SHELF[0]]))  # just started, so the RJ can truthfully say theirs is next
            st.metrics.making_s, st.leave_now = [], False
            events = st.subscribe()
            events._maxsize = 0
            reply = await self.patiently(self.answered, text)
            st.unsubscribe(events)
            if reply["changes"] and reply["lines"]:
                break
            st.state = BASE
        else:
            raise SystemExit(f"The RJ changed nothing for: {text}")
        spoken: dict[str, dict] = {}
        for e in list(events._queue):
            if e["kind"] == "speech":
                spoken.setdefault(e["id"], {"host": e["host"], "sound": b""})["sound"] += base64.b64decode(e["sound"])
        voices = [{**keep(np.frombuffer(v["sound"], "<i2").astype(np.float32) / 32768, VOICE_RATE, f"answer{n}_{i}"), "host": v["host"], "text": line["text"]}
                  for i, (v, line) in enumerate(zip(spoken.values(), reply["lines"]))]
        st.leave_now = False  # a full-length song
        await self.patiently(st._make, None)
        track = st.queue[-1]
        arrival = self.voices(await st._intro, f"arrival{n}") if st._intro else []
        self.made[track.id] = track
        self.tape["requests"].append({"text": text, "also": also, "changes": reply["changes"], "state": st.state.model_dump(mode="json"), "voices": voices, "arrival": arrival,
                                      "song": self.song(track, f"song{n}")})
        self.write()
        print(f"{text!r}: {reply['lines'][0]['text']}\n  {track.title}, {track.played_as.genre}, {track.analysis.end:.0f}s: {track.arrangement.described()}", flush=True)

    async def answered(self, text: str) -> dict:
        reply = await self.st.converse(text)
        if reply is None:
            raise ProviderError("the live voice is resting")
        return reply

    async def chat(self, after: str, before: dict, names: list[str], name: str) -> None:
        """A talk segment between a saved song and one that is on the tape."""
        st, old = self.st, self.saved[after]
        st.rjs = [hosts.HOSTS[n] for n in names]
        track = st._as_track(old)
        self.on(track)
        new = st._as_track(self.saved[SHELF[0]])
        new = type(new)(**{**new.__dict__, "title": before["title"], "played_as": new.played_as.model_copy(update={"genre": before["genre"]})})
        change = plan_talk(track.analysis, new.analysis).model_copy(update={"in_at": before["start"]})
        for _ in range(4):
            join = await self.patiently(st._make_join, track, new, change, "break")
            words = " ".join(v["text"] for v in join.voices).lower()
            if before["title"].lower() in words and "button" not in words and "space bar" not in words:  # the demo has none
                break
        else:
            raise SystemExit(f"No usable chat before {before['title']}. Run this again.")
        sound, _ = sf.read(join.path, always_2d=True)
        self.tape["breaks"].append({"after": self.id_of(after), "before": before["id"], "change": change.model_dump(), "join": keep(sound, RATE, name), "voices": self.voices(join.voices, f"{name}_voice")})
        self.write()
        print(f"{' and '.join(names)}, after {after}: {join.seconds:.0f}s", flush=True)

    def id_of(self, title: str) -> str:
        return next(s["id"] for s in self.tape["songs"] if s["title"] == title)

    async def everything(self) -> None:
        have = {s["title"] for s in self.tape["songs"]}
        for i, title in enumerate(SHELF):
            if title not in have:
                self.song(self.st._as_track(self.saved[title]), f"shelf{i}")
        done = {r["text"] for r in self.tape["requests"]}
        for n, (text, also) in enumerate(REQUESTS):
            if text not in done:
                await self.request(n, text, also)
        self.st.state = BASE
        if "hello" not in self.tape:
            self.tape["hello"] = self.voices(await self.patiently(self.st._perform, "welcome", []), "hello")
        by_text = {r["text"]: next(s for s in self.tape["songs"] if s["id"] == r["song"]) for r in self.tape["requests"]}
        made = {b["join"]["id"] for b in self.tape["breaks"]}
        if "chat0" not in made:
            await self.chat("Sun on My Side", by_text[REQUESTS[6][0]], ["rakim"], "chat0")
        if "chat1" not in made:
            await self.chat("Last Exit Open", by_text[REQUESTS[0][0]], ["rakim", "luna"], "chat1")
        self.st.state, self.st.rjs, self.st.queue, self.st.history = BASE, [hosts.HOSTS["rakim"]], [], []
        genres = sorted({s["genre"] for s in self.tape["songs"]}, key=list(GENRES).index)
        shot = self.st.snapshot()
        self.tape["snapshot"] = {**{k: v for k, v in shot.items() if k not in ("now", "next", "hello", "queue")}, "genres": ["for you", *genres], "stations": [], "saved": [], "awaited": None,
                                 "making": None, "music_ready": True, "live": True, "can_undo": False, "holding": False, "rj": "on"}
        self.tape["states"] = {g: apply_patch(BASE, StatePatch(genre=g))[0].model_dump(mode="json") for g in genres} | {"for you": BASE.model_dump(mode="json")}
        self.tape["order"] = [s["id"] for s in self.tape["songs"]]
        self.tape["openings"] = [s["id"] for s in self.tape["songs"] if s["title"] != "Who Ate My Leftovers"]
        self.write()
        random.seed()
        print(f"Done: {len(self.tape['songs'])} songs, {sum(f.stat().st_size for f in AUDIO.glob('*')) / 1e6:.0f}MB. Now run scripts/build_demo.py")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--music", default="http://127.0.0.1:8001")
    folder = Path(tempfile.mkdtemp())
    try:
        asyncio.run(Recorder(ap.parse_args().music, folder).everything())
    finally:
        shutil.rmtree(folder, ignore_errors=True)
