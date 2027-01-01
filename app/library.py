"""Saved songs: the ones that come with the radio, and the ones the listener keeps.

Either kind plays when nothing new is ready, or when somebody asks for it by name.
"""

import json
import random
import re
import shutil
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from .analysis import SongAnalysis
from .genres import FOR_YOU, NEAREST
from .models import StationState, StationType
from .places import ASSETS

# Genres that can stand in for each other while something new is being made
KIN = [{"chill rap", "trap", "lo-fi hip hop", "r&b"}, {"metal", "rock", "pop punk", "indie rock"}, {"edm", "techno", "deep house", "french house", "uk garage", "synthwave", "drum and bass", "heavy drum and bass"},
       {"pop", "disco", "funk", "french house", "edm", "synthwave"}, {"country", "acoustic folk", "blues", "soul"}, {"jazz", "bossa nova", "soul", "blues", "r&b", "lo-fi hip hop"},
       {"ambient", "cinematic orchestral", "lo-fi hip hop"}, {"reggae", "afrobeats", "reggaeton", "funk"}]


def far(genre: str, wanted: dict[str, float]) -> float:
    """How unlike the wanted genres this one is, 0 to 2."""
    if genre in wanted:
        return 0.4 * (1 - wanted[genre])
    genre, wanted = NEAREST.get(genre, genre), {NEAREST.get(g, g): w for g, w in wanted.items()}  # one the listener added is judged by the one it's closest to
    if genre in wanted:
        return 0.6
    return 0.9 if any(genre in k and k & wanted.keys() for k in KIN) else 2.0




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
    band_file: str | None = None  # the same song without the singer, to play under the RJs
    moods: list[str] = []
    kept: bool = False            # saved by the listener
    lyrics: str = ""
    station: dict = {}            # how a kept song was asked for and played, to make more like it
    arrangement: dict = {}

    @property
    def language(self) -> str:
        try:
            return StationState(**self.station).language
        except ValueError:  # saved by another version
            return ""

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

    def rename(self, title: str, new: str) -> str | None:
        """Give a kept song another name. Its files stay where they are. None if it can't be done."""
        track = next((t for t in self.kept if t.title == title), None)
        if track is None or not new or any(t.title.lower() == new.lower() for t in self.everything if t is not track):
            return None
        card = track.path.with_suffix(".json")
        saved = json.loads(card.read_text(encoding="utf-8"))
        saved["track"]["title"] = new
        fresh = card.with_suffix(".new")
        fresh.write_text(json.dumps(saved), encoding="utf-8")
        fresh.replace(card)
        track.title = new
        return new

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

    def pick_opening(self, state: StationState, before: list[str], rng: random.Random, fondness: Callable[[SavedTrack], float]) -> SavedTrack:
        """Any song that suits the station, but none of the ones it opened with lately."""
        fits = [t for t in self.everything if t.comedy == (state.station_type is StationType.unhinged) and t.vocals == state.has_vocals
                and (t.clean or not state.clean_mode) and (state.genre in (FOR_YOU, t.genre)) and fondness(t) > -1]
        fits = fits if len(fits) > 1 else [t for t in self.everything if not t.comedy and t.vocals and (t.clean or not state.clean_mode)]
        fresh = [t for t in fits if t.file not in before] or [t for t in fits if t.file != (before or [""])[-1]] or fits or self.everything
        return rng.choices(fresh, [2.0 ** (2 * fondness(t)) for t in fresh])[0]

    def pick_fallback(self, state: StationState, recent: list[str] = (), rng: random.Random | None = None,
                      fondness: Callable[[SavedTrack], float] = lambda t: 0) -> SavedTrack:
        """The closest saved track, avoiding recent ones. Always returns something."""

        def distance(t: SavedTrack) -> float:
            score = 0.0
            if state.genre != FOR_YOU:
                score = far(t.genre, dict(state.blend) or {state.genre: 1.0}) + abs(t.bpm - state.bpm) / 60
                # What they share decides between songs of one kind, not between kinds
                score -= min(0.6, 0.2 * len(set(t.moods) & set(state.moods)) + 0.1 * len(set(t.instruments) & set(state.instruments)))
            if rng:  # so the closest few take turns
                liking = fondness(t)
                score += rng.uniform(0, 0.5 if state.genre != FOR_YOU else 2.0) - liking + 8 * (liking <= -1)
            score += 5 * sum(1 for x in state.exclusions if x == t.genre or x in t.instruments)
            score += 4 * (t.vocals and state.has_vocals and t.language != state.language)
            score += 4 * (t.vocals and not state.has_vocals)  # vocals would surprise people
            score += 3 * (t.comedy != (state.station_type is StationType.unhinged))
            score += 0.4 * (state.has_vocals and not t.vocals)
            score += 10 * (state.clean_mode and not t.clean)
            score -= 0.5 * t.kept  # they liked it
            return score + (20 if t.file in recent else 0)

        return min(self.everything, key=distance)
