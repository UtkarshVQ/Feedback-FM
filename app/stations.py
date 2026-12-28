"""The listener's own stations, kept in data/stations.json."""

import json
from pathlib import Path

from .models import StationState

MOST = 40


class Stations:
    def __init__(self, path: Path):
        self.path, self.all = path, []
        try:
            for x in json.loads(path.read_text(encoding="utf-8")):
                self.all.append(StationState(**x))
        except (OSError, ValueError, TypeError):
            pass  # none yet, or a damaged file: keep whatever could be read

    def get(self, name: str) -> StationState | None:
        """By name, however it was typed or heard."""
        def plain(x: str) -> str:
            return "".join(c for c in x.lower() if c.isalnum())
        return next((s for s in self.all if plain(s.name) == plain(name)), None) if plain(name) else None

    def save(self, state: StationState) -> None:
        """A station with the same name is replaced."""
        state, old = state.model_copy(update={"revision": 0}), self.get(state.name)
        if old:
            self.all[self.all.index(old)] = state
        else:
            self.all.append(state)
        self.all = self.all[-MOST:]
        self._write()

    def delete(self, name: str) -> bool:
        old = self.get(name)
        if old:
            self.all.remove(old)
            self._write()
        return old is not None

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")  # so a crash halfway can't lose them all
        new.write_text(json.dumps([s.model_dump(mode="json", exclude={"revision"}) for s in self.all], ensure_ascii=False, indent=1), encoding="utf-8")
        new.replace(self.path)
