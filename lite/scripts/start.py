"""Start the radio, then open http://127.0.0.1:8020

    .venv/Scripts/python scripts/start.py          # real songs (needs the GPU)
    .venv/Scripts/python scripts/start.py --mock   # synthesizer songs, no GPU
    .venv/Scripts/python scripts/start.py --open   # and open the page in the browser: what start.bat does
"""

import argparse
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import launch, product  # noqa: E402


def is_radio(address: str) -> bool:
    try:
        with urllib.request.urlopen(address, timeout=3) as page:
            return b"<title>Feedback FM" in page.read(4000)
    except OSError:
        return False


def _open_when_ready(address: str) -> None:
    for _ in range(240):
        if is_radio(address):
            webbrowser.open(address)
            return
        time.sleep(.5)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="synthesizer songs, no GPU")
    ap.add_argument("--port", type=int, default=product.PORT)
    ap.add_argument("--music-port", type=int, default=product.MUSIC_PORT)
    ap.add_argument("--open", action="store_true", help="open the page in the browser")
    args = ap.parse_args()
    address = f"http://127.0.0.1:{args.port}"
    if args.open and is_radio(address):
        print("The radio is already running. Opening its page.")
        webbrowser.open(address)
        sys.exit()

    def ready():
        print(f"Open {address}   (Ctrl+C to stop)")
        if args.open:
            threading.Thread(target=_open_when_ready, args=(address,), daemon=True).start()
    try:
        launch.run(args.port, args.music_port, args.mock, reuse=True, ready=ready)
    except (launch.CantStart, product.NoMusic) as e:
        sys.exit(str(e))
