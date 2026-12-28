"""Finds the song someone means: "leftovers" is "Who Ate My Leftovers"."""

import re
from difflib import SequenceMatcher

SMALL = {"the", "a", "an", "my", "that", "song", "one", "track", "again", "please", "called", "it", "is", "of", "to", "for", "me", "and"}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


_ALIKE = re.compile(r"\b(?:songs?|music|something|anything|stuff|sounds?|more|tracks?|tunes?|ones?|nothing|nowhere|things?)\b[^.!?]{0,25}?\b(?:like|similar to|close to)\b|\bsimilar to\b"
                    r"|\b(?:that|the|this|same|exact)(?: \w+)? (?:vibe|energy|sound|style|feel|mood)\b")
_NOT = re.compile(r"\b(?:don't|dont|do not|stop|never|no more|less|enough|quit)\b[^.!?,]{0,30}$")


def _named(text: str, titles: list[str]) -> tuple[str, int, int] | None:
    """The longest title said in full, and where."""
    said, found = " ".join(_words(text)), []
    for t in titles:
        name = " ".join(_words(re.sub(r"\s*\([^()]*\)\s*$", "", t)))
        if name and (m := re.search(rf"(?<!\S){re.escape(name)}(?:'s)?(?!\S)", said)):
            found.append((t, m.start(), m.end()))
    return max(found, key=lambda x: x[2] - x[1], default=None)


def song_to_match(text: str, titles: list[str]) -> str | None:
    """The song the next ones should sound like: "play music similar to Dead Battery". Whatever else was understood, that's what was asked."""
    named = _named(text, titles)
    if named is None:
        return None
    said = " ".join(_words(text))
    before, after = said[: named[1]], said[named[2]:]
    alike = [m for part in (before, after) for m in _ALIKE.finditer(part)]
    if not alike or any(_NOT.search(before[: m.start()]) for m in _ALIKE.finditer(before)):
        return None
    return named[0]


def song_to_play(text: str, titles: list[str]) -> str | None:
    """ "play Dead Battery and ...": the song itself is wanted too."""
    named, said = _named(text, titles), " ".join(_words(text))
    if named is None:
        return None
    asked = re.compile(rf"\b(?:play|put on|hear|drop|spin)(?: me)? {re.escape(said[named[1]: named[2]])}(?!\S)")
    return named[0] if any(not _NOT.search(said[: m.start()]) for m in asked.finditer(said)) else None


def only_compared(text: str, title: str) -> bool:
    """ "play songs like Dead Battery" names it only to compare with: that song itself isn't wanted."""
    named, said = _named(text, [title]), " ".join(_words(text))
    if named is None:
        return False
    mentions = [m.start() for m in re.finditer(rf"(?<!\S){re.escape(said[named[1]: named[2]])}(?!\S)", said)]
    return all(re.search(r"\b(?:like|similar to|close to)(?: the song)? $", said[:at]) for at in mentions)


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
