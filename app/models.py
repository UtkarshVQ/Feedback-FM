"""The data the whole app passes around."""

import re
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import languages

MIN_BPM, MAX_BPM = 50, 200
USUAL_BPM, USUAL_KEY = 116, "C major"
Singer = Literal["any", "woman", "man", "duet", "choir", "rap"]


class StationType(str, Enum):
    instrumental = "instrumental"
    vocal = "vocal"
    unhinged = "unhinged"


def normalise_key(text: str) -> str:
    """'a min', 'Bb', 'f# major' -> 'A minor', 'Bb major', 'F# major'."""
    m = re.fullmatch(r"\s*([A-Ga-g])\s*(#|b|sharp|flat)?\s*(major|minor|maj|min|m)?\s*", text)
    if not m:
        raise ValueError(f"not a musical key: {text!r}")
    accidental = {"sharp": "#", "flat": "b"}.get(m[2], m[2] or "")
    return f"{m[1].upper()}{accidental} {'minor' if m[3] in ('minor', 'min', 'm') else 'major'}"


class StationState(BaseModel):
    """What the station should sound like. Never edited in place: see state.apply_patch."""

    model_config = ConfigDict(frozen=True)

    revision: int = 0
    genre: str = "pop"
    bpm: int = USUAL_BPM
    key: str = USUAL_KEY
    moods: tuple[str, ...] = ("happy",)
    instruments: tuple[str, ...] = ("synth", "bass", "drums")
    exclusions: tuple[str, ...] = ()
    station_type: StationType = StationType.vocal
    topics: tuple[str, ...] = ()
    clean_mode: bool = False
    sound: str = ""                    # what the listener described beyond a genre: "filtered disco loops"
    lyric_style: tuple[str, ...] = ()  # wishes about the writing: "more intricate rhymes"
    language: str = ""                 # what it is sung in. Empty is English: see languages.py
    lead: str = ""                     # the instrument that plays the tune, if one should stand out
    singer: Singer = "any"             # "any" is whoever usually sings in this genre
    blend: tuple[tuple[str, float], ...] = ()    # shares of a mix of genres, largest first. `genre` is the largest. See blend.py
    balance: tuple[tuple[str, float], ...] = ()  # the same for the instruments at the front of the band
    name: str = ""                     # if it is one of the listener's own stations

    @model_validator(mode="before")
    @classmethod
    def _language(cls, v):
        """It used to be a wish about the writing, which nothing could take back. Stations and songs saved then are put right here."""
        wishes = v.get("lyric_style") if isinstance(v, dict) else None
        if isinstance(wishes, (list, tuple)):
            found = [languages.only_a_language(w) if isinstance(w, str) else None for w in wishes]
            if any(x is not None for x in found):
                v = {**v, "lyric_style": tuple(w for w, x in zip(wishes, found) if x is None), "language": v.get("language") or next(x for x in reversed(found) if x is not None)}
        return v

    @field_validator("bpm")
    @classmethod
    def _bpm(cls, v):
        return max(MIN_BPM, min(MAX_BPM, v))

    @field_validator("key")
    @classmethod
    def _key(cls, v):
        return normalise_key(v)

    @property
    def has_vocals(self) -> bool:
        return self.station_type is not StationType.instrumental


class StatePatch(BaseModel):
    """Changes to make to a station. Anything left empty stays as it is.

    The rule-based parser and the LLM both produce this, so they are merged,
    checked and explained by the same code.
    """

    genre: str | None = None
    bpm: int | None = None
    tempo_factor: float | None = Field(None, ge=0.5, le=2.0, description="1.15 = 15% faster")
    key: str | None = None
    add_moods: list[str] = []
    remove_moods: list[str] = []
    add_instruments: list[str] = []
    remove_instruments: list[str] = Field([], description="feature less, but still allowed")
    exclude: list[str] = Field([], description="must not be heard at all")
    station_type: StationType | None = None
    add_topics: list[str] = []
    remove_topics: list[str] = []
    clean_mode: bool | None = None
    sound: str | None = None
    add_lyric_style: list[str] = []
    remove_lyric_style: list[str] = []
    language: str | None = Field(None, description="what the songs are sung in. Empty is English")
    lead: str | None = Field(None, description="the instrument in front, or 'none'")
    singer: Singer | None = None
    blend: dict[str, float] | None = Field(None, description="shares of several genres, from the page's mixer")
    balance: dict[str, float] | None = Field(None, description="shares of several instruments. Empty for no preference")


    @field_validator("language")
    @classmethod
    def _named(cls, v):
        return v if v is None else languages.named(v)


Action = Literal["undo", "more_like_this", "keep_vibe", "skip", "previous", "pause", "resume", "save", "play", "remove", "host", "station", "rj", "dislike"]


class Line(BaseModel):
    """Something an RJ says."""

    host: str
    text: str


class Interpretation(BaseModel):
    """How a listener's message was understood."""

    patch: StatePatch
    action: Action | None = None
    target: str | None = None  # the song to play or remove, the host to bring on, the station to tune to, or on, muted or off for the RJ
    like_song: str | None = None  # the next songs should sound like this one
    replies: list[Line] = []   # what the RJ says back, when the AI wrote it. Otherwise stock lines are used
    notes: list[str] = []  # contradictions, or things we could not act on
    source: str = "rules"

    @property
    def understood(self) -> bool:
        return self.action is not None or self.like_song is not None or self.patch != StatePatch()


class Arrangement(BaseModel):
    """How the band plays one particular song: see arrange.py."""
    parts: dict[str, str] = {}  # which kind of each instrument: "synth" -> "glassy FM bells"
    guest: str = ""             # something extra that joins in
    voice: str = ""             # empty for whoever usually sings
    colour: str = ""
    star: str = ""              # the instrument this song is built around, if the listener asked for any the genre doesn't usually have
    words: str = ""             # the songwriter's own version of all that, which replaces it

    def described(self) -> str:
        return self.words or ", ".join(x for x in [*self.parts.values(), self.guest, self.colour] if x)


class Lyrics(BaseModel):
    title: str
    text: str  # with [Verse] and [Chorus] tags
    topic: str | None = None
    band: str = ""  # how the songwriter wants it played


class SongRequest(BaseModel):
    state: StationState
    seconds: float = 135
    seed: int = 0
    lyrics: Lyrics | None = None
    arrangement: Arrangement | None = None


class GeneratedSong(BaseModel):
    path: Path
    band: Path | None = None  # the same song without the singer
    seconds: float
    provider: str
    cost_usd: float = 0.0
    title: str | None = None
    # Real songs come with lyric timings and how loud the singing is. Only the mock knows for certain.
    lyric_lines: list[dict] = []
    vocal_db: list[float] | None = None
    star_heard: float | None = None  # how clearly the instrument the song is built around can be heard, 0 to 1
    parts: dict[str, list[float]] = {}  # how clearly each instrument is heard, every few seconds
    true_vocal_spans: list[tuple[float, float]] | None = None


class Speech(BaseModel):
    path: Path
    seconds: float
    text: str
    cost_usd: float = 0.0


DjEvent = Literal["welcome", "change", "unclear", "break", "arrival", "trouble"]


class Context(BaseModel):
    """What an RJ knows while talking, besides the station itself."""

    hosts: list[tuple[str, str, str]] = [("Rakim", "dry", "")]  # name, style, about
    playing: str = ""
    queue: list[str] = []
    songs: list[str] = []   # every song that can be asked for by name
    stations: list[str] = []  # the listener's own
    talk: list[str] = []    # the conversation so far, oldest first
    paused: bool = False
