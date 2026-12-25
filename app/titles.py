"""Finds the song someone means: "leftovers" is "Who Ate My Leftovers"."""

import re
from difflib import SequenceMatcher

SMALL = {"the", "a", "an", "my", "that", "song", "one", "track", "again", "please", "called", "it", "is", "of", "to", "for", "me", "and"}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def match_title(asked: str, titles: list[str], least: float = 0.75) -> str | None:
    """The best matching title, or None if nothing is close."""
    want = [w for w in _words(asked) if w not in SMALL] or _words(asked)
    if not want:
        return None

    def score(title: str) -> float:
        have = _words(title)
        close = [max((SequenceMatcher(None, w, h).ratio() for h in have), default=0) for w in want]
        words = sum(c for c in close if c >= 0.8) / len(want)
        # Every word asked for is there: prefer the title with the fewest others
        return max(words, SequenceMatcher(None, " ".join(_words(asked)), " ".join(have)).ratio()) - 0.01 * len(have)

    best = max(titles, key=score, default=None)
    return best if best is not None and score(best) >= least - 0.1 else None
