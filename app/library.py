"""Saved fallback tracks and jingles: what plays when nothing new is ready."""

import json
import random
from pathlib import Path

from pydantic import BaseModel

from .models import StationState

ASSETS = Path(__file__).resolve().parent.parent / "assets"


class SavedTrack(BaseModel):
    file: str
    title: str
    seconds: float
    genre: str
    bpm: int
    key: str
    instruments: list[str]
    vocals: bool = False
    clean: bool = True

    @property
    def path(self) -> Path:
        return ASSETS / self.file


class Library:
    def __init__(self, manifest: Path = ASSETS / "library.json"):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.fallbacks = [SavedTrack(**t) for t in data["fallbacks"]]
        self.jingles = [ASSETS / f for f in data["jingles"]]
        self.static = ASSETS / data["static"]

    def pick_fallback(self, state: StationState, recent: list[str] = ()) -> SavedTrack:
        """The closest saved track, avoiding recent ones. Always returns something."""

        def distance(t: SavedTrack) -> float:
            score = 0.0 if t.genre == state.genre else 2.0
            score += abs(t.bpm - state.bpm) / 40
            score += 5 * sum(1 for x in state.exclusions if x == t.genre or x in t.instruments)
            score += 4 * (t.vocals and not state.has_vocals)  # vocals would surprise people
            score += 1 * (state.has_vocals and not t.vocals)
            score += 10 * (state.clean_mode and not t.clean)
            return score + (20 if t.file in recent else 0)

        return min(self.fallbacks, key=distance)

    def pick_jingle(self) -> Path:
        return random.choice(self.jingles)
