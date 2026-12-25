"""Start the radio, then open http://127.0.0.1:8000

    .venv/Scripts/python scripts/start.py          # real songs (needs the GPU)
    .venv/Scripts/python scripts/start.py --mock   # synthesizer songs, no GPU
"""

import argparse
import os
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ACESTEP = Path(os.environ.get("ACESTEP_HOME", ROOT.parent / "ACE-Step-1.5"))


def in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="synthesizer songs, no GPU")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--music-port", type=int, default=8001)
    args = ap.parse_args()
    if in_use(args.port):
        sys.exit(f"Port {args.port} is already in use. Is the radio already running?")

    music = log = None
    if args.mock:
        os.environ["MUSIC_PROVIDER"] = "mock"
    else:
        os.environ["MUSIC_PROVIDER"] = "acestep"
        os.environ["ACESTEP_URL"] = f"http://127.0.0.1:{args.music_port}"
        if in_use(args.music_port):
            print("Using the music server that is already running.")
        else:
            python = ACESTEP / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            if not python.exists():
                sys.exit(f"ACE-Step is not at {ACESTEP}. Set ACESTEP_HOME, or use --mock.")
            (ROOT / "data").mkdir(exist_ok=True)
            log = open(ROOT / "data" / "music_server.log", "w", encoding="utf-8")
            music = subprocess.Popen([str(python), str(ROOT / "music_server" / "launch.py"), "--port", str(args.music_port)],
                                     stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1"})
            print("Loading the music model. Saved songs play until it is ready, in a minute or two.")
    try:
        import uvicorn

        from app.main import create_app
        print(f"Open http://127.0.0.1:{args.port}   (Ctrl+C to stop)")
        uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning", timeout_graceful_shutdown=3)
    finally:
        if music:
            if os.name == "nt":  # /T also ends the real Python process behind the venv's launcher
                subprocess.run(["taskkill", "/PID", str(music.pid), "/T", "/F"], capture_output=True)
            else:
                music.terminate()
            log.close()
