"""Every song this radio has written, so that no lyrics are ever used for two songs. Kept on this computer in data/songbook.json.

It also holds spare lyrics, written while Gemini is available and used, once each, when it isn't.
"""

import json
import re
from pathlib import Path

from .models import Lyrics

SAME_LINES = 3    # with this many whole lines in common, two songs are the same song
WORDS = 4         # shorter lines, like "hold on, hold on", may turn up in any song
KEEP = 5000       # songs remembered
SPARES = 6


def plain_title(title: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", re.sub(r"\s*\([^()]*\)\s*$", "", title.lower().replace("'", "").replace("’", "")) or title.lower()))


def lines_of(text: str) -> set[str]:
    out = (re.findall(r"[^\W_]+", x.lower().replace("'", "").replace("’", "")) for x in text.splitlines() if not x.startswith("["))
    return {" ".join(words) for words in out if len(words) >= WORDS}


class Songbook:
    def __init__(self, path: Path | None = None):
        self.path, self.songs, self.spares = path, [], []  # oldest first: {"title", "lines"}, and lyrics with "comedy" and "rapped"
        self.new = not (path and path.exists())
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path else {}
            self.songs = [s for s in data["songs"] if isinstance(s["title"], str) and isinstance(s["lines"], list)]
            self.spares = [s for s in data["spares"] if isinstance(s["title"], str) and isinstance(s["text"], str)]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._titles, self._lines = set(), {}
        for n, s in enumerate(self.songs):
            self._index(n, s)

    def _index(self, n: int, song: dict) -> None:
        self._titles.add(plain_title(song["title"]))
        for line in song["lines"]:
            self._lines.setdefault(line, set()).add(n)

    def _write(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_suffix(".new")
            fresh.write_text(json.dumps({"songs": self.songs[-KEEP:], "spares": self.spares}, ensure_ascii=False), encoding="utf-8")
            fresh.replace(self.path)
        except OSError:
            pass

    def heard(self, words: Lyrics) -> bool:
        """Whether this is a song we already had, whatever it is called or however it is played."""
        if plain_title(words.title) in self._titles:
            return True
        shared: dict[int, int] = {}
        for line in lines_of(words.text):
            for n in self._lines.get(line, ()):
                shared[n] = shared.get(n, 0) + 1
        return max(shared.values(), default=0) >= SAME_LINES

    def add(self, *songs: tuple[str, str]) -> None:
        """Titles and words. A song that is made is no longer spare."""
        for title, text in songs:
            song = {"title": title, "lines": sorted(lines_of(text))}
            self._index(len(self.songs), song)
            self.songs.append(song)
            self.spares = [s for s in self.spares if s["title"] != title]
        self._write()

    def titles(self, most: int = 60) -> list[str]:
        """The latest ones, and the spares."""
        return [s["title"] for s in [*self.songs[-most:], *self.spares]]

    def put_by(self, words: Lyrics, comedy: bool, rapped: bool) -> bool:
        if self.heard(words) or any(plain_title(s["title"]) == plain_title(words.title) or len(lines_of(s["text"]) & lines_of(words.text)) >= SAME_LINES for s in self.spares):
            return False
        self.spares.append({"title": words.title, "text": words.text, "comedy": comedy, "rapped": rapped})
        self._write()
        return True

    def spare(self, comedy: bool, rapped: bool) -> Lyrics | None:
        """One that suits. It stays here until the song is made."""
        fits = [s for s in self.spares if s.get("comedy") == comedy and not self.heard(Lyrics(title=s["title"], text=s["text"]))]
        fits.sort(key=lambda s: s.get("rapped") != rapped)
        return Lyrics(title=fits[0]["title"], text=fits[0]["text"]) if fits else None
