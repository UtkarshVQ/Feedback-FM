"""Start the radio, then open http://127.0.0.1:8020

    .venv/Scripts/python scripts/start.py          # real songs (needs the GPU)
    .venv/Scripts/python scripts/start.py --mock   # synthesizer songs, no GPU
    .venv/Scripts/python scripts/start.py --open   # and open the page in the browser: what start.bat does
"""

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ENGINE, MUSIC = ROOT / "engine" / "ace-server.exe", ROOT / "models" / "music"


def in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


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


def _warm_up(thing) -> None:
    try:
        thing.load()
    except Exception as e:
        print(f"{type(thing).__name__} isn't available: {e}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="synthesizer songs, no GPU")
    ap.add_argument("--port", type=int, default=8020)
    ap.add_argument("--music-port", type=int, default=8021)
    ap.add_argument("--open", action="store_true", help="open the page in the browser")
    args = ap.parse_args()
    address = f"http://127.0.0.1:{args.port}"
    from app.config import best_available, load_env
    load_env()
    best_available()
    if in_use(args.port):
        if args.open and is_radio(address):
            print("The radio is already running. Opening its page.")
            webbrowser.open(address)
            sys.exit()
        sys.exit(f"Port {args.port} is already in use. Is the radio already running?")

    music = log = None
    if args.mock:
        os.environ["MUSIC_PROVIDER"] = "mock"
    else:
        os.environ["MUSIC_PROVIDER"] = "engine"
        os.environ["ENGINE_URL"] = f"http://127.0.0.1:{args.music_port}"
        if in_use(args.music_port):
            sys.exit(f"Port {args.music_port} is already in use. Is the music engine still running from last time?")
        if not ENGINE.exists() or not any(MUSIC.glob("*.gguf")):
            sys.exit("The music engine isn't here yet. Run scripts/get_models.py once, or use --mock.")
        (ROOT / "data").mkdir(exist_ok=True)
        log = open(ROOT / "data" / "engine.log", "w", encoding="utf-8")
        # Without --keep-loaded it holds one part of the model at a time, and turning the result into sound in small pieces takes 2GB instead of 6
        music = subprocess.Popen([str(ENGINE), "--models", str(MUSIC), "--host", "127.0.0.1", "--port", str(args.music_port), "--vae-chunk", "256",
                                  *os.environ.get("ENGINE_OPTIONS", "").split()], stdout=log, stderr=subprocess.STDOUT)
        print("Saved songs play until the first new one is ready.")
    try:
        import uvicorn

        from app import config
        from app.ears import Ears
        from app.main import create_app
        from app.station import EVERYTHING, Station
        talks = os.environ["LANGUAGE_PROVIDER"]
        print("The RJ is using Gemini." if talks == "gemini" else "No Gemini key in .env, so the RJ only knows simple requests.")
        if os.environ["SPEECH_PROVIDER"] == "mock":
            print("No voice files yet, so the RJ mumbles. Run scripts/get_models.py once.")
        ears = Ears()
        providers = config.load_providers(words=ears)
        print("The RJs speak live." if providers.live else "The RJs use the voices on this computer.")
        # The live voice hears and speaks by itself. The others load when it is unavailable
        for thing in () if providers.live else (providers.speech, ears):
            if hasattr(thing, "load"):
                threading.Thread(target=_warm_up, args=(thing,), daemon=True).start()
        print(f"Open {address}   (Ctrl+C to stop)")
        if args.open:
            threading.Thread(target=_open_when_ready, args=(address,), daemon=True).start()
        uvicorn.run(create_app(Station(providers, state=EVERYTHING), ears), host="127.0.0.1", port=args.port, log_level="warning", timeout_graceful_shutdown=3)
    finally:
        if music:
            music.terminate()
            music.wait()
            log.close()
