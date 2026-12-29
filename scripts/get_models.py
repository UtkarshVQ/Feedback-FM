"""Download the models into this folder. Free, and only needed once. Run it again if it was interrupted: it goes on where it stopped.

    .venv/Scripts/python scripts/get_models.py

Every file is checked against the fingerprint of the one this project was made with.
"""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.downloads import Downloads, Trouble, pinned  # noqa: E402
from app.places import MODELS  # noqa: E402

ELSEWHERE = ("ACE-Step", "models/torch", "models/listener")  # ACE-Step's side fetches these itself


def wanted() -> Downloads:
    skip = (*ELSEWHERE, *(["models/whisper"] if any(MODELS.glob("models--*whisper*/snapshots/*/model.bin")) else []))  # from before it had a folder of its own
    return Downloads([f for f in pinned() if not f["path"].startswith(skip)])


def get() -> None:
    files, over = wanted(), threading.Event()

    def tell():
        while not over.wait(1):
            p = files.progress()
            print(f"\r{p['done'] / p['total']:5.0%} of {p['total'] / 1e9:.1f}GB  {p['now'][:40]:40}", end="", flush=True)
    threading.Thread(target=tell, daemon=True).start()
    try:
        files.run()
    except Trouble as e:
        sys.exit(f"\n{e}.")
    finally:
        over.set()
    print("\nReady")


if __name__ == "__main__":
    get()
