"""What makes this radio this one: its name, its ports, what it needs, and the program that makes its songs. The rest is the same in both versions."""

import os
import subprocess

from .places import DATA, HOME

NAME, VERSION = "Feedback FM Lite", "1.0.0"
PORT, MUSIC_PORT = 8020, 8021                      # started from the project
APP_PORTS = {"desk": 47620, "radio": 47621, "music": 47622}  # started as an app
CARD_MB, CARD_WORDS = 3500, "an NVIDIA graphics card with 4GB of memory"
DISK_GB = 10
SMALLER = ""  # what to try on a computer that can't run this one
MUSIC, MUSIC_URL = "engine", "ENGINE_URL"
SETTLES = "Saved songs play until the first new one is ready."
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ENGINE, MODELS = HOME / "engine", HOME / "models" / "music"
# The parts of the engine that come with the app (acestep.cpp, MIT). NVIDIA's own library is downloaded
SHIPPED = ["ace-server.exe", "ggml-base.dll", "ggml-cpu-alderlake.dll", "ggml-cpu-haswell.dll", "ggml-cpu-icelake.dll", "ggml-cpu-sandybridge.dll", "ggml-cpu-skylakex.dll", "ggml-cpu-sse42.dll", "ggml-cpu-x64.dll", "ggml-cuda.dll", "ggml.dll"]


class NoMusic(Exception):
    """Why songs can't be made, in words for the listener."""


def start_music(port: int) -> subprocess.Popen:
    """Start the program that makes the songs. Its messages go to data/engine.log."""
    if not (ENGINE / "ace-server.exe").exists() or not any(MODELS.glob("*.gguf")):
        raise NoMusic("The music engine isn't here yet. Run scripts/get_models.py once, or use --mock.")
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / "engine.log", "w", encoding="utf-8") as log:
        # Without --keep-loaded it holds one part of the model at a time, and turning the result into sound in small pieces takes 2GB instead of 6
        return subprocess.Popen([str(ENGINE / "ace-server.exe"), "--models", str(MODELS), "--host", "127.0.0.1", "--port", str(port), "--vae-chunk", "256", *os.environ.get("ENGINE_OPTIONS", "").split()],
                                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=QUIET)


def load_providers(ears):
    from . import config
    return config.load_providers(words=ears)
