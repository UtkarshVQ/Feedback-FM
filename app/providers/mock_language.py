"""Rule-based parser, saved songs and stock DJ lines. No AI, never fails.

It is both the no-key mode and the backup when Gemini is unavailable.
"""

import random
import re

from .. import lyrics
from ..models import Context, DjEvent, Interpretation, Line, Lyrics, StationState, StationType
from ..rules_parser import parse

# {genre} the station, {changes} what was asked for, {last} and {next} the songs either side
DJ_LINES = {
    "dry": {
        "welcome": ["You're on the air with {host}. Tonight it's {genre}, made while you wait.",
                    "Evening. {host} here. It's {genre} until somebody complains."],
        "change": ["Right. {changes}. Give me a minute, the band reads slowly.",
                   "{changes}. I'd have got there eventually.",
                   "Fine by me. {changes}. It's on the way."],
        "unclear": ["I heard every word and understood none of it. Try a mood, a tempo or an instrument.",
                    "Lost me there. Give me a genre and I'll take it from that."],
        "next_song": ["That was {last}. This is {next}. I had nothing to do with either.",
                      "{last}, about ten seconds longer than it needed to be. Here's {next}.",
                      "Still here. Next up, {next}.",
                      "The coffee machine is broken again, so here's {next}."],
        "trouble": ["The band is having a moment. Here's one from the shelf."],
    },
    "lively": {
        "welcome": ["Hello hello, it's {host}! We've got {genre} and nowhere to be!",
                    "You found us! {host} here, playing {genre}, and I already love this one."],
        "change": ["Oh, good call! {changes}. It's on its way!",
                   "Yes! {changes}. I was hoping you'd say that.",
                   "{changes}? Done. Don't go anywhere!"],
        "unclear": ["Ooh, say that again a different way? A mood, a tempo, an instrument, anything!",
                    "I love the confidence, I just didn't catch the meaning. Try me with a genre!"],
        "next_song": ["That was {last}, and I'm still humming it! Here comes {next}!",
                      "Okay, turn this up. This is {next}!",
                      "{last}, everybody! And now, fresh out of the oven, {next}!",
                      "I danced through that whole thing. Next up, {next}!"],
        "trouble": ["Tiny hiccup with the band! Here's a favourite while they sort it out!"],
    },
}
# With both on air, the other one answers. Works after any line above.
ANSWERS = {
    "dry": {"welcome": "I'm here as well. Contractually.",
            "change": "I'll tell the band. They'll sulk.", "next_song": "It's fine. I'll allow it."},
    "lively": {"welcome": "And I'm here to keep things cheerful!", "change": "Ooh, I'm staying up for this one!",
               "next_song": "Don't listen to that, you were tapping your foot!"},
}


class MockLanguage:
    name = "rules"

    def __init__(self):
        self._saved = {kind: lyrics.load(kind) for kind in ("radio", "comedy", "topic")}

    async def interpret(self, text: str, state: StationState, context: Context | None = None) -> Interpretation:
        return parse(text, state, context)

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

    async def talk(self, event: DjEvent, state: StationState, details: list[str], seed: int, context: Context | None = None) -> list[Line]:
        """`details` is the list of changes, or for "unclear", what was confusing."""
        rng, cast = random.Random(seed), (context or Context()).hosts
        host, style, _ = cast[seed % len(cast)]
        if event == "unclear" and details:
            return [Line(host=host, text=" ".join(details))]
        # Bans matter most to the listener, so say those first
        ordered = sorted(details, key=lambda d: not d.startswith("never play"))
        if any(d.startswith("never play") for d in details):  # don't also say "less drums"
            ordered = [d for d in ordered if not (d.startswith("instruments") and "+" not in d)]
        changes = " and ".join(_spoken(d) for d in ordered[:2]) or "new sound"
        about = {k: v for k, _, v in (d.partition(": ") for d in details)}
        line = rng.choice(DJ_LINES[style][event]).format(
            host=host, genre=state.genre, changes=changes[0].upper() + changes[1:], last=about.get("just played", "that one"),
            next=re.sub(r" \([^()]*\)$", "", about.get("next", "the next one")))
        lines = [Line(host=host, text=line)]
        if len(cast) > 1 and event in ANSWERS["dry"]:
            other = cast[(seed + 1) % len(cast)]
            lines.append(Line(host=other[0], text=ANSWERS[other[1]][event]))
        return lines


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
            "sound": after, "lyrics": "a word with the songwriter", "allowed again": f"{value} can come back"}.get(label, f"{label} {value}")
