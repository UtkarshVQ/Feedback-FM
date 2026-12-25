"""Download the RJ's voice and hearing into models/ (about 350MB and 480MB). Free, and only needed once.

    .venv/Scripts/python scripts/get_models.py
"""
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.ears import Ears  # noqa: E402
from app.providers.kokoro import FILES  # noqa: E402

SOURCE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"

if __name__ == "__main__":
    for path in FILES:
        if not path.exists():
            print("Downloading", path.name)
            path.parent.mkdir(exist_ok=True)
            part = path.with_suffix(".part")
            urllib.request.urlretrieve(SOURCE + path.name, part)
            part.replace(path)
    print("Downloading the listening model if it isn't here yet")
    Ears().load()
    print("Ready")
