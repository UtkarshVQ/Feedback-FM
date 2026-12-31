"""What makes this radio this one: its name, its ports, what it needs, and the program that makes its songs. The rest is the same in both versions."""

import os
import subprocess
from pathlib import Path

from .places import DATA, HOME, ROOT

NAME, VERSION = "Feedback FM", "1.1.0"
PORT, MUSIC_PORT = 8000, 8001                      # started from the project
APP_PORTS = {"desk": 47610, "radio": 47611, "music": 47612}  # started as an app
CARD_MB, CARD_WORDS = 7500, "an NVIDIA graphics card with 8GB of memory"
DISK_GB = 22
SMALLER = "Feedback FM Lite is made for 4GB cards."  # what to try on a computer that can't run this one
MUSIC, MUSIC_URL = "acestep", "ACESTEP_URL"
SETTLES = "The music model is loading. That takes a minute or two, and saved songs play till then."
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class NoMusic(Exception):
    """Why songs can't be made, in words for the listener."""


def ace_step() -> Path:
    return Path(os.getenv("ACESTEP_HOME", "").strip() or (HOME if HOME != ROOT else ROOT.parent) / "ACE-Step-1.5")


def music_python() -> Path:
    """The Python that ACE-Step runs in."""
    return ace_step() / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def start_music(port: int) -> subprocess.Popen:
    """Start the program that makes the songs. Its messages go to data/music_server.log."""
    if not music_python().exists():
        raise NoMusic(f"The music model isn't set up: there is no {music_python()}.\n"
                      "Install ACE-Step 1.5 there (https://github.com/ace-step/ACE-Step-1.5), or put ACESTEP_HOME=its folder in .env.\n"
                      "To try the radio without it: start.bat --mock")
    DATA.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONUTF8": "1", "ACESTEP_HOME": str(ace_step())}
    if HOME != ROOT:
        env |= {"TORCH_HOME": str(HOME / "models" / "torch"), "LISTENER_HOME": str(HOME / "models" / "listener"), "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_SYMLINKS_WARNING": "1"}
    with open(DATA / "music_server.log", "w", encoding="utf-8") as log:
        return subprocess.Popen([str(music_python()), str(ROOT / "music_server" / "launch.py"), "--port", str(port)], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, creationflags=QUIET)


def load_providers(ears):
    from . import config
    return config.load_providers()
