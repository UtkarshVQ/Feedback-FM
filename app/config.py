"""Settings, read from environment variables (or a .env file you load yourself)."""

import os
from dataclasses import dataclass
from pathlib import Path

from .providers.acestep import AceStep
from .providers.base import LanguageProvider, MusicProvider, SpeechProvider
from .providers.faulty import Faulty
from .providers.mock_language import MockLanguage
from .providers.mock_music import MockMusic
from .providers.mock_speech import MockSpeech

FIRST_SONG_S = 75     # the first song after a correction: short, so the change arrives sooner
BUFFER = 2            # songs kept ready
COMBINE_S = 1.5       # corrections closer together than this make one new song, not several
DATA = Path(__file__).resolve().parent.parent / "data"
SONG_S = (60, 150)  # later songs are as long as their lyrics need: see lyrics.natural_length

# Real providers are added here: Gemini and Kokoro in step 4
MUSIC = {"mock": MockMusic, "acestep": AceStep}
LANGUAGE = {"rules": MockLanguage}
SPEECH = {"mock": MockSpeech}


@dataclass
class Providers:
    music: MusicProvider
    language: LanguageProvider
    speech: SpeechProvider


def _build(kind: str, options: dict, default: str):
    name = os.getenv(f"{kind}_PROVIDER", default)
    if name not in options:
        raise ValueError(f"{kind}_PROVIDER={name!r} is not one of: {', '.join(options)}")
    delay, fail = float(os.getenv(f"{kind}_DELAY_S", 0)), float(os.getenv(f"{kind}_FAIL_RATE", 0))
    provider = options[name]()
    return Faulty(provider, delay, fail) if delay or fail else provider


def load_providers() -> Providers:
    return Providers(music=_build("MUSIC", MUSIC, "mock"), language=_build("LANGUAGE", LANGUAGE, "rules"),
                     speech=_build("SPEECH", SPEECH, "mock"))
