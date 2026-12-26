"""Leave the radio running with a pretend listener, and measure what goes wrong.

    .venv/Scripts/python evaluation/long_run.py --minutes 30                    # real songs; needs the music server on port 8001
    .venv/Scripts/python evaluation/long_run.py --minutes 10 --mock --skip 8    # hundreds of quick songs, to find leaks

The listener asks for something every few minutes, skips, pauses, changes the RJ and tunes around.
Uses its own folder and port, so the radio itself is left alone. Adds its results to evaluation/LONG_RUN.md.
"""
import argparse
import asyncio
import ctypes
import json
import os
import random
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FOLDER = ROOT / "data" / "long_run"
ASKS = ["a bit slower please", "switch to funk", "sing about losing my keys", "no saxophone", "make it darker", "undo", "something for cooking dinner", "faster",
        "how was your day?", "switch to synthwave", "more like this", "put a harmonica up front", "keep it clean", "switch to rock", "make it sadder", "what do you think of this one?"]
SAMPLE_S = 10


def memory_mb() -> float:
    """What this program is using."""
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong), *((n, ctypes.c_size_t) for n in ("peak", "working", "a", "b", "c", "d", "pagefile", "peak_pagefile"))]
    x = Counters(cb=ctypes.sizeof(Counters))
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
    k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(x), x.cb)
    return x.pagefile / 1e6


def disk_mb() -> float:
    return sum(p.stat().st_size for p in FOLDER.rglob("*") if p.is_file()) / 1e6


async def main(args) -> None:
    global FOLDER
    FOLDER = FOLDER / str(args.port)  # so two can run side by side
    from app import config
    from app.main import create_app
    from app.station import Station
    config.load_env()
    os.environ["MUSIC_PROVIDER"] = "mock" if args.mock else "acestep"
    os.environ["ACESTEP_URL"] = args.music
    if args.quiet:
        os.environ["LIVE"] = "off"
        os.environ["LANGUAGE_PROVIDER"] = "rules"
        os.environ["SPEECH_PROVIDER"] = "mock"
    config.best_available()
    import httpx
    import uvicorn
    shutil.rmtree(FOLDER, ignore_errors=True)
    station = Station(config.load_providers(), folder=FOLDER, seed=5)
    server = uvicorn.Server(uvicorn.Config(create_app(station), host="127.0.0.1", port=args.port, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.1)
    problems, rng, events = [], random.Random(3), station.subscribe()

    async def follow():  # an open page
        while True:
            e = await events.get()
            if e["kind"] == "problem":
                problems.append((round((time.monotonic() - began) / 60, 1), e["text"][:160]))

    began, samples, replies = time.monotonic(), [], []
    page = asyncio.create_task(follow())
    asks, said = 0, asyncio.create_task(asyncio.sleep(0))
    next_ask, next_skip = began + min(45, args.ask), began + (args.skip or 150)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{args.port}", timeout=60, limits=httpx.Limits(max_keepalive_connections=0)) as http:

        async def say(text: str):
            t = time.monotonic()
            r = await http.post("/api/say", json={"text": text})
            replies.append((round(time.monotonic() - t, 1), r.status_code))

        while (gone := time.monotonic() - began) < args.minutes * 60:
            now = time.monotonic()
            if now >= next_ask and said.done():
                said = asyncio.create_task(say(ASKS[asks % len(ASKS)]))
                asks, next_ask = asks + 1, now + args.ask * rng.uniform(0.7, 1.3)
                if asks % 7 == 0:
                    await http.post("/api/pause")
                    await asyncio.sleep(5)
                    await http.post("/api/resume")
                if asks % 9 == 0:
                    await http.post("/api/rj", json={"mode": rng.choice(["off", "muted"])})
                elif asks % 9 == 2:
                    await http.post("/api/rj", json={"mode": "on"})
            if now >= next_skip:
                await http.post("/api/next")
                next_skip = now + (args.skip or rng.uniform(150, 400))
            if not samples or gone - samples[-1][0] >= SAMPLE_S:
                samples.append((gone, memory_mb(), disk_mb(), len(station.queue), station.metrics.dead_air_s))
            await asyncio.sleep(0.5)
        await asyncio.gather(said, return_exceptions=True)
        numbers = (await http.get("/api/state")).json()["metrics"]
    page.cancel()
    server.should_exit = True
    await serving
    report(args, samples, numbers, problems, replies)


def report(args, samples, m, problems, replies) -> None:
    settled = [s for s in samples if s[0] >= min(180, samples[-1][0] / 3)]  # loading things at the start isn't a leak
    third = max(1, len(settled) // 3)
    early, late = (sorted(s[1] for s in part)[third // 2] for part in (settled[:third], settled[-third:]))
    hours = samples[-1][0] / 3600
    middle = lambda v: "not measured" if v is None else f"{v}s (middle value)"  # noqa: E731
    rows = {
        "Songs made / played": f"{m['songs_made']} / {m['songs_played']}", "Played from the shelf": m["saved_played"], "Silence": f"{m['dead_air_s']}s",
        "Requests": f"{len(replies)}, {sum(c != 200 for _, c in replies)} failed", "RJ's first word after": middle(m["rj_voice_s"]),
        "Change heard after": middle(m["change_audible_s"]), "One song takes": middle(m["making_s"]),
        "Memory, early and late": f"{early:.0f} MB, {late:.0f} MB", "Most disk used at once": f"{max(s[2] for s in samples):.0f} MB",
        "Disk at the end": f"{samples[-1][2]:.0f} MB", "Problems that were handled": m["failures"], "Songs rejected": m["rejected"]}
    name = f"{time.strftime('%d %B %Y')}: {hours * 60:.0f} minutes, {'quick synthesizer songs' if args.mock else 'real songs'}{f', skipping every {args.skip}s' if args.skip else ''}"
    out = [f"## {name}", "", "| | |", "|---|---|", *(f"| {k} | {v} |" for k, v in rows.items()), ""]
    out += ["What went wrong:", "", *(f"- at {t} min: {text}" for t, text in problems[:25]), ""] if problems else ["Nothing went wrong.", ""]
    path = ROOT / "evaluation" / "LONG_RUN.md"
    old = path.read_text(encoding="utf-8") if path.exists() else "# Long runs\n\nWritten by `long_run.py`.\n\n"
    path.write_text(old + "\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out).encode("ascii", "replace").decode())
    (FOLDER / "samples.json").write_text(json.dumps(samples))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--mock", action="store_true", help="synthesizer songs, no GPU")
    ap.add_argument("--quiet", action="store_true", help="no Gemini: the backup rules and a mumbling RJ")
    ap.add_argument("--skip", type=float, default=0, help="skip to the next song this often, in seconds")
    ap.add_argument("--ask", type=float, default=150, help="ask for something about this often, in seconds")
    ap.add_argument("--music", default="http://127.0.0.1:8001")
    ap.add_argument("--port", type=int, default=8011)
    asyncio.run(main(ap.parse_args()))
