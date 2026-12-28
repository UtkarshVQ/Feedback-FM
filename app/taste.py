"""What the listener likes, learnt from the thumbs. Kept on this computer in data/taste.json.

A song is a handful of features ("genre:trap", "part:smoky tenor saxophone", "tempo:slow"). A like
or a dislike counts for all of them, newer ones for more. Nothing here overrules what the listener
asks for: it only tips the choices they left open.
"""

import json
import math
import time
from pathlib import Path

KEEP = 400          # ratings remembered
HALF_LIFE = 60      # ratings after which one counts half
PULL = 2.0          # how strongly a liked or disliked thing changes its odds


def tempo(bpm: float) -> str:
    return "slow" if bpm < 90 else "medium" if bpm < 125 else "fast"


class Taste:
    def __init__(self, path: Path | None = None):
        self.path, self.ratings = path, []  # oldest first: {"song", "title", "liked", "features", "when"}
        try:
            self.ratings = [r for r in json.loads(path.read_text(encoding="utf-8")) if {"song", "title", "liked", "features"} <= r.keys()] if path else []
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        self._count()

    def _count(self) -> None:
        self._sums: dict[str, tuple[float, float]] = {}
        for age, r in enumerate(reversed(self.ratings)):
            w = 0.5 ** (age / HALF_LIFE)
            for f in r["features"]:
                up, all_ = self._sums.get(f, (0.0, 0.0))
                self._sums[f] = up + (w if r["liked"] else -w), all_ + w

    def rate(self, song: str, title: str, liked: bool | None, features: list[str]) -> None:
        """None takes a rating back."""
        self.ratings = [r for r in self.ratings if r["song"] != song]
        if liked is not None:
            self.ratings.append({"song": song, "title": title, "liked": liked, "features": list(features), "when": round(time.time())})
        self.ratings = self.ratings[-KEEP:]
        self._count()
        self._write()

    def forget(self) -> None:
        self.ratings = []
        self._count()
        self._write()

    def said(self, song: str) -> bool | None:
        return next((r["liked"] for r in self.ratings if r["song"] == song), None)

    def score(self, feature: str) -> float:
        """-1 to 1. One thumb alone doesn't settle anything."""
        up, all_ = self._sums.get(feature, (0.0, 0.0))
        return up / (all_ + 2)

    def weight(self, feature: str) -> float:
        return math.exp(PULL * self.score(feature))

    def of(self, features: list[str]) -> float:
        """How much they'd like a whole song."""
        return sum(map(self.score, features)) / max(1, len(features))

    def learnt(self, most: int = 6) -> dict[str, list[str]]:
        """The clearest likes and dislikes, in plain words."""
        def words(f: str) -> str:
            kind, _, what = f.partition(":")
            return {"tempo": f"{what} songs", "mode": f"{what} keys", "mood": f"{what} songs"}.get(kind, what)
        ranked = sorted(self._sums, key=self.score, reverse=True)
        return {"likes": list(dict.fromkeys(words(f) for f in ranked if self.score(f) >= 0.45))[:most],
                "dislikes": list(dict.fromkeys(words(f) for f in reversed(ranked) if self.score(f) <= -0.45))[:most]}

    def _write(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps(self.ratings, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError:
            pass  # a full disk must not stop the music
