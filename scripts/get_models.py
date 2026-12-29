"""Download the RJ's voice and hearing into models/ (about 1.4GB in all). Free, and only needed once.

    .venv/Scripts/python scripts/get_models.py
"""
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.ears import MODELS, Ears  # noqa: E402
from app.providers import chatterbox  # noqa: E402
from app.providers.kokoro import FILES  # noqa: E402

SIZE = "backup voices and hearing, about 1.4GB"
SOURCE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def missing() -> bool:
    return not all(f.exists() for f in (*chatterbox.FILES, *FILES)) or not any(MODELS.glob("models--*whisper*/snapshots/*/model.bin"))


def get() -> None:
    print("Downloading the RJs' voices if they aren't here yet")
    from huggingface_hub import hf_hub_download
    for path in chatterbox.FILES:
        if not path.exists():
            hf_hub_download("ResembleAI/chatterbox-turbo-ONNX", path.relative_to(chatterbox.MODELS).as_posix(), local_dir=chatterbox.MODELS)
    for path in FILES:
        if not path.exists():
            print("Downloading the backup voice:", path.name)
            path.parent.mkdir(exist_ok=True)
            part = path.with_suffix(".part")
            urllib.request.urlretrieve(SOURCE + path.name, part)
            part.replace(path)
    print("Downloading the listening model if it isn't here yet")
    Ears().load()
    print("Ready")


if __name__ == "__main__":
    get()
