"""What every provider must do. Mock and real versions are interchangeable."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from ..hosts import Host
from ..models import Context, DjEvent, GeneratedSong, Interpretation, Line, Lyrics, SongRequest, Speech, StationState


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

    async def interpret(self, text: str, state: StationState, context: Context) -> Interpretation: ...

    async def write_lyrics(self, state: StationState, seconds: float, seed: int, avoid: Sequence[str] = (), band: str = "", star: str = "", taste: dict[str, list[str]] | None = None) -> Lyrics:
        """`avoid` is the titles of recent songs, `band` a suggestion for how it could be played, `star` the instrument it is built around, `taste` what the listener likes and dislikes."""
        ...

    async def talk(self, event: DjEvent, state: StationState, details: list[str], seed: int, context: Context) -> list[Line]:
        """What the RJs say. With two of them, they may answer each other."""
        ...


class SpeechProvider(Protocol):
    name: str

    async def speak(self, text: str, folder: Path, host: Host | None = None, urgent: bool = True) -> Speech:
        """`urgent` is for something said right now, ahead of anything being prepared."""
        ...
