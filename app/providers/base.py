"""What every provider must do. Mock and real versions are interchangeable."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from ..models import DjEvent, GeneratedSong, Interpretation, Lyrics, SongRequest, Speech, StationState


class ProviderError(Exception):
    """The provider failed. The station carries on with a fallback."""


class RateLimited(ProviderError):
    """Out of free quota for now."""


class NotReady(ProviderError):
    """Still starting up. Not a failure, just try again soon."""


class MusicProvider(Protocol):
    name: str

    async def generate(self, request: SongRequest, folder: Path) -> GeneratedSong: ...


class LanguageProvider(Protocol):
    name: str

    async def interpret(self, text: str, state: StationState) -> Interpretation: ...

    async def write_lyrics(self, state: StationState, seconds: float, seed: int, avoid: Sequence[str] = ()) -> Lyrics:
        """`avoid` is the titles of recent songs."""
        ...

    async def dj_line(self, event: DjEvent, state: StationState, details: list[str], seed: int) -> str: ...


class SpeechProvider(Protocol):
    name: str

    async def speak(self, text: str, folder: Path) -> Speech: ...
