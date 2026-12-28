"""Settings, read from environment variables and the .env file."""

import os
from dataclasses import dataclass
from pathlib import Path

from .providers.base import LanguageProvider, MusicProvider, SpeechProvider
from .providers.engine import Engine
from .providers.faulty import Faulty
from .providers.gemini import Gemini
from .providers.live import Live
from .providers.mock_language import MockLanguage
from .providers.mock_music import MockMusic
from .providers.mock_speech import MockSpeech
from .providers.voices import Voices

FIRST_SONG_S = 75     # the first song after a correction: short, so the change arrives sooner
SOLO_S = 12           # extra room for the instrument a song is built around
BUFFER = 3            # songs kept ready, so there is something to choose from
PAUSED_BUFFER = 5     # get further ahead while paused
COMBINE_S = 1.5       # corrections closer together than this make one new song, not several
DATA = Path(__file__).resolve().parent.parent / "data"
SONG_S = (60, 150)  # later songs are as long as their lyrics need: see lyrics.natural_length

MUSIC = {"mock": MockMusic, "engine": Engine}
LANGUAGE = {"rules": MockLanguage, "gemini": Gemini}
SPEECH = {"mock": MockSpeech, "voices": Voices}


def load_env(path: Path = DATA.parent / ".env") -> None:
    """Read NAME=value lines. Anything already set in the terminal wins."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, equals, value = line.partition("=")
        name, value = name.strip(), value.split(" #")[0].strip().strip("\"'")
        if equals and value and name and not name.startswith("#"):
            os.environ.setdefault(name, value)


def best_available() -> None:
    """Use Gemini if there is a key and the real voices if their files are here, unless told otherwise."""
    os.environ.setdefault("LANGUAGE_PROVIDER", "gemini" if os.getenv("GEMINI_API_KEY", "").strip() else "rules")
    os.environ.setdefault("SPEECH_PROVIDER", "voices" if Voices.available() else "mock")


@dataclass
class Providers:
    music: MusicProvider
    language: LanguageProvider
    speech: SpeechProvider
    live: Live | None = None  # speaks and listens directly. Without it, the other three do the same in steps


def _build(kind: str, options: dict, default: str):
    name = os.getenv(f"{kind}_PROVIDER", default)
    if name not in options:
        raise ValueError(f"{kind}_PROVIDER={name!r} is not one of: {', '.join(options)}")
    delay, fail = float(os.getenv(f"{kind}_DELAY_S", 0)), float(os.getenv(f"{kind}_FAIL_RATE", 0))
    provider = options[name]()
    return Faulty(provider, delay, fail) if delay or fail else provider


def _live() -> Live | None:
    wanted = os.getenv("LIVE", "on").strip().lower() not in ("off", "0", "no", "false")
    return Live() if wanted and os.getenv("LANGUAGE_PROVIDER") == "gemini" and os.getenv("GEMINI_API_KEY", "").strip() else None


def load_providers(words=None) -> Providers:
    """`words` is the Whisper that times the lyrics of new songs."""
    music = {**MUSIC, "engine": lambda: Engine(words=words)}
    return Providers(music=_build("MUSIC", music, "mock"), language=_build("LANGUAGE", LANGUAGE, "rules"),
                     speech=_build("SPEECH", SPEECH, "mock"), live=_live())
