"""Put the demo together: a folder of plain files that any free web host can serve. No server, GPU or key.

    .venv/Scripts/python scripts/build_demo.py            # writes dist/
    .venv/Scripts/python scripts/build_demo.py --serve    # and shows it at http://127.0.0.1:8080
"""
import argparse
import functools
import http.server
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.genres import GENRES  # noqa: E402
from app.library import Library  # noqa: E402

NOTE = """<div id="tapenote" hidden>
    <p class="dim">This is a recording. Try one of these:</p>
    <div id="requests" class="chips"></div>
  </div>
  """
STYLE = """
/* The demo */
#tapenote p { font-size: .92rem; margin-bottom: 8px } .station #tapenote { margin-top: 14px } .station #requests { display: grid; justify-items: start; gap: 0 } .station #requests button { font-size: .9rem; min-height: 26px; padding: 1px 8px; margin-left: -8px; background: none; border-color: transparent; text-align: left } .station #requests button:hover { text-decoration: underline } .host:has(#talk li) #tapenote p, .demo #sound { display: none } .demo .station > :is(h4, .switch, #topics) { display: none } .demo :is(#casting, #talkto, #quick, #whotitle, #whotitle + .switch, #opendesign, #band, #tab-talk, #tab-taste, #tab-inside, .mixbar, .own, #find, #save, #songmenu, #ready, #saved .round:last-child, #addtopic, .check, [data-kind]:not([aria-checked=true])) { display: none !important }
"""


def build(out: Path, recording: Path = ROOT / "demo" / "recording") -> None:
    if not (recording / "recording.json").exists():
        sys.exit("Nothing recorded yet. Run scripts/record_demo.py first.")
    if out.exists():
        if not (out / "recording.json").exists() and any(out.iterdir()):
            sys.exit(f"{out} holds something else. Choose another folder with --out.")
        shutil.rmtree(out)
    shutil.copytree(recording, out)
    for script in (ROOT / "web").glob("*.js"):
        if script.name in ("listen.js", "tuner.js"):  # those pages need a radio behind them
            continue
        shutil.copy(script, out / script.name)
    shutil.copytree(ROOT / "web" / "fonts", out / "fonts")
    shutil.copy(ROOT / "demo" / "demo.js", out / "demo.js")
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for old, new in ((' src="app.js"', ' src="demo.js"'), ('<form id="say">', NOTE + '<form id="say">')):
        assert page.count(old) == 1, old
        page = page.replace(old, new)
    (out / "index.html").write_text(page, encoding="utf-8")
    (out / "style.css").write_text((ROOT / "web" / "style.css").read_text(encoding="utf-8") + STYLE, encoding="utf-8")
    tape = json.loads((out / "recording.json").read_text(encoding="utf-8"))
    recorded = {song.get("genre") for song in tape["songs"]}
    library = Library()
    saved = {t.title: t for t in library.fallbacks}
    for song in tape["songs"]:  # who plays, for the colours behind the words
        ours = saved.get(song["title"])
        if ours:
            song["instruments"], song["parts"] = ours.instruments, library.analysis[ours.file].parts
        elif not song.get("band"):
            song["instruments"] = GENRES[song["genre"]].instruments if song.get("genre") in GENRES else []
    tape["kit"] = {"genres": {name: {"bpm": g.bpm, "moods": g.moods} for name, g in GENRES.items() if name in recorded}, "recorded": True}  # what the mixer offers
    (out / "recording.json").write_text(json.dumps(tape, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    files = [f for f in out.rglob("*") if f.is_file()]
    print(f"{out}: {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.0f}MB. The largest is {max(f.stat().st_size for f in files) / 1e6:.1f}MB.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--serve", action="store_true")
    args = ap.parse_args()
    build(args.out)
    if args.serve:
        print("Open http://127.0.0.1:8080   (Ctrl+C to stop)")
        http.server.ThreadingHTTPServer(("127.0.0.1", 8080), functools.partial(http.server.SimpleHTTPRequestHandler, directory=args.out)).serve_forever()
