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

NOTE = """<section id="tapenote" class="card" hidden>
  <h3>You're hearing a recording</h3>
  <p class="dim">Every song, voice and answer here was made by the real station, which writes and records new music on its owner's computer and answers whatever you ask it. Try one of the requests it was asked:</p>
  <div id="requests" class="chips"></div>
</section>

"""
STYLE = """
/* The demo */
#tapenote p { max-width: 70ch; margin-bottom: 12px } .demo #casting, .demo #talkto, .demo #hint, .demo .host > .chips, .demo #whotitle, .demo #whotitle + .switch, .demo #opendesign, .demo #settings, .demo #gear, .demo #save, .demo #addtopic, .demo .check, .demo [data-kind]:not([aria-checked=true]) { display: none !important }
"""


def build(out: Path, recording: Path = ROOT / "demo" / "recording") -> None:
    if not (recording / "recording.json").exists():
        sys.exit("Nothing recorded yet. Run scripts/record_demo.py first.")
    if out.exists():
        if not (out / "recording.json").exists() and any(out.iterdir()):
            sys.exit(f"{out} holds something else. Choose another folder with --out.")
        shutil.rmtree(out)
    shutil.copytree(recording, out)
    for name in ("app.js", "player.js", "talk.js", "words.js", "design.js"):
        shutil.copy(ROOT / "web" / name, out / name)
    shutil.copy(ROOT / "demo" / "demo.js", out / "demo.js")
    (out / "assets").mkdir()
    shutil.copy(ROOT / "assets" / "static.wav", out / "assets" / "static")
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for old, new in ((' src="app.js"', ' src="demo.js"'), ('<section class="card host">', NOTE + '<section class="card host">')):
        assert page.count(old) == 1, old
        page = page.replace(old, new)
    (out / "index.html").write_text(page, encoding="utf-8")
    (out / "style.css").write_text((ROOT / "web" / "style.css").read_text(encoding="utf-8") + STYLE, encoding="utf-8")
    tape = json.loads((out / "recording.json").read_text(encoding="utf-8"))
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
