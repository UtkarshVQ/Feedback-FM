"""Saved original songs, used without a Gemini key or when Gemini is unavailable.

Each .txt file is a full song for 90-150 seconds of music. The first line is
"# Title | genres it suits". radio = the usual songs, comedy = unhinged stations,
topic = written around whatever the listener asked for.
"""

import re
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
SHORT_S = 80  # below this there is only room for one verse


class SavedSong(NamedTuple):
    title: str
    genres: list[str]
    text: str


def load(kind: str | Path) -> list[SavedSong]:
    songs = []
    for path in sorted((HERE / kind).glob("*.txt")):
        first, _, text = path.read_text(encoding="utf-8").partition("\n")
        title, _, genres = first.removeprefix("# ").partition(" | ")
        songs.append(SavedSong(title.strip(), [g.strip() for g in genres.split(",") if g.strip()], text.strip()))
    return songs


def fit(text: str, seconds: float) -> str:
    """Too many words make the singer rush, so short songs stop after the first chorus, sung twice."""
    if seconds > SHORT_S:
        return text
    kept, chorus = [], None
    for section in re.split(r"\n\n(?=\[)", text):
        kept.append(section)
        if section.startswith("[Chorus"):
            chorus = section
            break
    return "\n\n".join([*kept, *([chorus] if chorus else []), "[Outro]"])


def natural_length(text: str) -> int:
    """Seconds of music these words fill. Ask for more and the band plays on alone for up to 40 seconds.

    Measured from real songs: about 4.3 seconds per sung line, 2.9 when rapped, plus an intro and outro.
    """
    seconds, rapped = 20.0, False
    for line in text.splitlines():
        if line.startswith("["):
            rapped = "rap" in line
        elif line.strip():
            seconds += 2.9 if rapped else 4.3
    return round(min(150, max(60, seconds)))


def _cliche_pattern() -> re.Pattern:
    lines = (HERE / "cliches.txt").read_text(encoding="utf-8").splitlines()
    phrases = [re.escape(x.strip()).replace(r"\*", r"\w*") for x in lines if x.strip() and not x.startswith("#")]
    return re.compile(r"\b(?:" + "|".join(phrases) + r")\b", re.IGNORECASE)


CLICHES = _cliche_pattern()


def cliches(text: str) -> list[str]:
    """Stock phrases found in some lyrics. Used to check what Gemini writes."""
    return sorted({m.lower() for m in CLICHES.findall(text)})
