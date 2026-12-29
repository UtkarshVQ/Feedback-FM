"""Starts everything the radio needs, and stops it again. Used by scripts/start.py and by the app."""

import os
import socket
import subprocess
import sys
import threading
from collections.abc import Callable

from . import product
from .config import best_available, load_env


class CantStart(Exception):
    pass


def in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def _warm_up(thing) -> None:
    try:
        thing.load()
    except Exception as e:
        print(f"{type(thing).__name__} isn't available: {e}")


def _end(music: subprocess.Popen) -> None:
    if os.name == "nt":  # /T also ends the real Python process behind a venv's launcher
        subprocess.run(["taskkill", "/PID", str(music.pid), "/T", "/F"], capture_output=True, creationflags=product.QUIET)
    else:
        music.terminate()
    music.wait(10)


def run(port: int, music_port: int, mock: bool = False, reuse: bool = False, stop: threading.Event | None = None, ready: Callable[[], None] | None = None) -> None:
    """Play until Ctrl+C, or until `stop` is set. `reuse`: use a music server that is running already."""
    load_env()
    best_available()
    if in_use(port):
        raise CantStart(f"Port {port} is already in use. Is the radio already running?")
    music = None
    os.environ["MUSIC_PROVIDER"] = "mock" if mock else product.MUSIC
    if not mock:
        os.environ[product.MUSIC_URL] = f"http://127.0.0.1:{music_port}"
        if not in_use(music_port):
            music = product.start_music(music_port)
            print(product.SETTLES)
        elif reuse:
            print("Using the music server that is already running.")
        else:
            raise CantStart(f"Port {music_port} is already in use. Is the music model still running from last time?")
    try:
        import uvicorn

        from .ears import Ears
        from .main import create_app
        from .station import EVERYTHING, Station
        print("The RJ is using Gemini." if os.environ["LANGUAGE_PROVIDER"] == "gemini" else "No Gemini key, so the RJ only knows simple requests.")
        if os.environ["SPEECH_PROVIDER"] == "mock":
            print("No voice files yet, so the RJ mumbles. Run scripts/get_models.py once.")
        ears = Ears()
        providers = product.load_providers(ears)
        print("The RJs speak live." if providers.live else "The RJs use the voices on this computer.")
        # The live voice hears and speaks by itself. The others load when it is unavailable
        for thing in () if providers.live else (providers.speech, ears):
            if hasattr(thing, "load"):
                threading.Thread(target=_warm_up, args=(thing,), daemon=True).start()

        class Server(uvicorn.Server):
            async def shutdown(self, sockets=None):
                await super().shutdown(sockets)
                if stop:  # everything is saved. Don't wait for work on a song that nobody will hear
                    if music:
                        _end(music)
                    sys.stdout.flush()
                    os._exit(0)

        server = Server(uvicorn.Config(create_app(Station(providers, state=EVERYTHING), ears), host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=3))
        if stop:
            def wait():
                stop.wait()
                server.should_exit = True
            threading.Thread(target=wait, daemon=True).start()
        if ready:
            ready()
        server.run()
    finally:
        if music:
            _end(music)
