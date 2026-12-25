"""Saved fallback tracks: what plays when nothing new is ready."""

import json
from pathlib import Path

from pydantic import BaseModel

from .analysis import SongAnalysis
from .models import StationState, StationType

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
    comedy: bool = False

    @property
    def path(self) -> Path:
        return ASSETS / self.file


class Library:
    def __init__(self, manifest: Path = ASSETS / "library.json"):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.fallbacks = [SavedTrack(**t) for t in data["fallbacks"]]
        self.static = ASSETS / data["static"]  # for turning the dial, never between songs
        self.analysis = {name: SongAnalysis(**a) for name, a in
                         json.loads((manifest.parent / "analysis.json").read_text(encoding="utf-8")).items()}

    def pick_fallback(self, state: StationState, recent: list[str] = ()) -> SavedTrack:
        """The closest saved track, avoiding recent ones. Always returns something."""

        def distance(t: SavedTrack) -> float:
            score = 0.0 if t.genre == state.genre else 2.0
            score += abs(t.bpm - state.bpm) / 40
            score += 5 * sum(1 for x in state.exclusions if x == t.genre or x in t.instruments)
            score += 4 * (t.vocals and not state.has_vocals)  # vocals would surprise people
            score += 3 * (t.comedy != (state.station_type is StationType.unhinged))
            score += 1 * (state.has_vocals and not t.vocals)
            score += 10 * (state.clean_mode and not t.clean)
            return score + (20 if t.file in recent else 0)

        return min(self.fallbacks, key=distance)
