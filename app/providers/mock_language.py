"""Rule-based parser, saved songs and stock DJ lines. No AI, never fails.

It is both the no-key mode and the backup when Gemini is unavailable.
"""

import random
import re

from .. import lyrics
from ..models import DjEvent, Interpretation, Lyrics, StationState, StationType
from ..rules_parser import parse

DJ_LINES = {
    "welcome": ["You're tuned to the only station that's still making the song up. Tonight, {genre}.",
                "Good evening. This is {genre}, freshly invented, no refunds."],
    "change": ["Message received. {changes}. Bear with me while I turn the big dial.",
               "Oh, you want that? Fine. {changes}. Coming right up.",
               "The listener has spoken. {changes}."],
    "unclear": ["I heard you. I didn't understand you, but I heard you. Try a mood, a tempo or an instrument.",
                "Lovely note. No idea what it means. Give me a genre and I'll do the rest."],
    "next_song": ["Still {genre}, still awake. Here's another.", "That one's over. This one isn't."],
    "trouble": ["The band is having a moment. Here's one from the shelf.",
                "Small technical hitch. Nobody touch anything. Here's an old favourite."],
}


class MockLanguage:
    name = "rules"

    def __init__(self):
        self._saved = {kind: lyrics.load(kind) for kind in ("radio", "comedy", "topic")}

    async def interpret(self, text: str, state: StationState) -> Interpretation:
        return parse(text, state)

    async def write_lyrics(self, state: StationState, seconds: float, seed: int, avoid=()) -> Lyrics:
        """A saved song, or for a listener's topic, a template built around it."""
        rng = random.Random(seed)
        topic = rng.choice(state.topics) if state.topics else None
        kind = "topic" if topic else "comedy" if state.station_type is StationType.unhinged else "radio"
        pool = self._saved[kind]
        # A fitting song not heard lately, then any song not heard lately, then a repeat
        fresh = [s for s in pool if s.title not in avoid]
        song = rng.choice([s for s in fresh if state.genre in s.genres] or fresh or pool)

        def fill(text):
            text = text.replace("{topic}", topic or "")
            return re.sub(r"(?m)^[a-z]", lambda m: m[0].upper(), text)

        return Lyrics(title=fill(song.title), text=fill(lyrics.fit(song.text, seconds)), topic=topic)

    async def dj_line(self, event: DjEvent, state: StationState, details: list[str], seed: int) -> str:
        """`details` is the list of changes, or for "unclear", what was confusing."""
        if event == "unclear" and details:
            return details[0]
        # Bans matter most to the listener, so say those first
        ordered = sorted(details, key=lambda d: not d.startswith("never play"))
        if any(d.startswith("never play") for d in details):  # don't also say "less drums"
            ordered = [d for d in ordered if not (d.startswith("instruments") and "+" not in d)]
        changes = " and ".join(_spoken(d) for d in ordered[:2]) or "new sound"
        line = random.Random(seed).choice(DJ_LINES[event])
        return line.format(genre=state.genre, changes=changes[0].upper() + changes[1:])


def _spoken(change: str) -> str:
    """'tempo: 78 → 90 BPM' reads badly aloud. Make it a phrase."""
    label, _, value = change.partition(": ")
    after = value.split(" → ")[-1]
    plus = [x[1:] for x in value.split(", ") if x.startswith("+")]
    minus = [x[1:] for x in value.split(", ") if x.startswith("−")]
    if label == "song topics" and plus:
        return f"a song about {' and '.join(plus)}"
    if label in ("mood", "instruments"):
        return f"more {' and '.join(plus)}" if plus else f"less {' and '.join(minus)}"
    return {"genre": f"we're going {after}", "tempo": f"{after.replace(' BPM', '')} beats a minute",
            "key": f"now in {after}", "station type": {"vocal": "somebody is going to sing", "instrumental": "nobody sings",
            "unhinged": "all bets are off"}.get(after, after), "never play": f"no more {value}",
            "allowed again": f"{value} can come back"}.get(label, f"{label} {value}")
