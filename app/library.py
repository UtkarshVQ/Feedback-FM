"""Saved songs: the ones that come with the radio, and the ones the listener keeps.

Either kind plays when nothing new is ready, or when somebody asks for it by name.
"""

import json
import re
import shutil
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
    band_file: str | None = None  # the same song without the singer, for gliding in and out
    moods: list[str] = []
    kept: bool = False            # saved by the listener
    lyrics: str = ""

    @property
    def path(self) -> Path:
        return ASSETS / self.file  # kept songs have a full path, which wins

    @property
    def band(self) -> Path | None:
        return ASSETS / self.band_file if self.band_file else None


class Library:
    def __init__(self, manifest: Path = ASSETS / "library.json", kept_folder: Path | None = None):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.fallbacks = [SavedTrack(**t) for t in data["fallbacks"]]
        self.static = ASSETS / data["static"]  # for turning the dial, never between songs
        self.analysis = {name: SongAnalysis(**a) for name, a in
                         json.loads((manifest.parent / "analysis.json").read_text(encoding="utf-8")).items()}
        self.kept_folder, self.kept = kept_folder, []
        for card in sorted(kept_folder.glob("*.json"), key=lambda p: p.stat().st_mtime) if kept_folder and kept_folder.exists() else []:
            try:
                saved = json.loads(card.read_text(encoding="utf-8"))
                self._add(SavedTrack(**saved["track"]), SongAnalysis(**saved["analysis"]))
            except (ValueError, KeyError):
                continue  # one damaged file must not stop the radio

    def _add(self, track: SavedTrack, analysis: SongAnalysis) -> SavedTrack | None:
        if not track.path.exists():
            return None
        self.kept.append(track)
        self.analysis[track.file] = analysis
        return track

    @property
    def everything(self) -> list[SavedTrack]:
        return [*self.kept, *self.fallbacks]

    def keep(self, song: Path, band: Path | None, analysis: SongAnalysis, **about) -> SavedTrack:
        """Copy a song into the listener's collection. It is never deleted automatically."""
        self.kept_folder.mkdir(parents=True, exist_ok=True)
        titles, title, n = {t.title for t in self.everything}, about.pop("title"), 2
        name = title
        while name in titles:
            name, n = f"{title} ({n})", n + 1
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "song"
        dest = self.kept_folder / f"{slug}{song.suffix}"
        shutil.copyfile(song, dest)
        if band and band.exists():
            shutil.copyfile(band, self.kept_folder / f"{slug}.band{band.suffix}")
            about["band_file"] = str(self.kept_folder / f"{slug}.band{band.suffix}")
        track = SavedTrack(file=str(dest), title=name, seconds=analysis.seconds, kept=True, **about)
        (self.kept_folder / f"{slug}.json").write_text(json.dumps({"track": track.model_dump(), "analysis": analysis.model_dump()}), encoding="utf-8")
        return self._add(track, analysis)

    def forget(self, title: str) -> bool:
        """Remove a song from the listener's collection, files and all."""
        track = next((t for t in self.kept if t.title == title), None)
        if track is None:
            return False
        self.kept.remove(track)
        for path in (track.path, track.band, track.path.with_suffix(".json")):
            if path and path.parent == self.kept_folder:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass  # playing right now: the missing card is enough to forget it
        return True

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
            score -= 0.5 * t.kept  # they liked it
            return score + (20 if t.file in recent else 0)

        return min(self.everything, key=distance)
