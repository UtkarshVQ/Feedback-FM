"""Rule-based parser, saved songs and stock DJ lines. No AI, never fails.

It is both the no-key mode and the backup when Gemini is unavailable.
"""

import random
import re

from .. import lyrics
from ..genres import FOR_YOU
from ..models import Context, DjEvent, Interpretation, Line, Lyrics, StationState, StationType
from ..rules_parser import parse
from .base import ProviderError

# {genre} the station, {changes} what was asked for
DJ_LINES = {
    "dry": {
        "welcome": ["You're on the air with {host}. Tonight it's {genre}, made while you wait.",
                    "Evening. {host} here. It's {genre} until somebody complains."],
        "change": ["Right. {changes}. Give me a minute, the band reads slowly.",
                   "{changes}. I'd have got there eventually.",
                   "Fine by me. {changes}. It's on the way."],
        "unclear": ["I heard every word and understood none of it. Try a mood, a tempo or an instrument.",
                    "Lost me there. Give me a genre and I'll take it from that."],
        "arrival": ["Took a minute, but here it is.", "Right. This is the one you asked for."],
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
        "arrival": ["Here it comes, this one's yours!", "Okay, it's ready! This is what you asked for!"],
        "trouble": ["Tiny hiccup with the band! Here's a favourite while they sort it out!"],
    },
}
# Talk segments between songs
BREAKS = {
    "dry": [
        "So there's a pigeon that sits outside this window. Every day, same spot. [sigh] And yesterday it, um, it brought a friend. They looked at me, they looked at each other, and they left. I've been reviewed. Let's see if you're kinder about this one. It's {next}.",
        "I moved a chair on Tuesday. That's it, that was the project. It's back where it was now, because, well, I'd got used to it. Anyway, if you did anything at all today, you're ahead of me. This is {next}.",
        "You know what nobody tells you about working nights? It's the lift. It talks. Going up, it says. To nobody. [chuckle] I've started saying thank you. Don't judge me. Listen to this instead, it's {next}.",
        "I used to say every song was thirty seconds too long. I've been thinking about that. I think it's twenty. I'm getting soft. Here, tell me if I'm wrong, just hold the button down and say so. This one's called {next}.",
    ],
    "lively": [
        "Okay, I have a theory. Everybody has one song they turn down when somebody walks in. Not off! Just, you know, down. [laugh] And that's your real favourite song. That's the one. So go on, hold the button and tell me yours. I'll go first after {next}.",
        "Right, so I got on the wrong bus this morning. And I knew! I knew by the second stop, and I just... stayed on? Because the driver was singing. Honestly, best twenty minutes of my week. This would've gone down very well on that bus. It's {next}.",
        "Can we talk about people who clap on their own at the end of a film? I used to laugh at them. And then last week, um, it was me. [chuckle] It just came out! I regret nothing. Get your hands ready, this is {next}.",
        "I've just found a biscuit in my coat pocket. In a coat I haven't worn since March! So now there's a decision to make, and I want you to know, I've already made it. [laugh] While I deal with that, here's {next}.",
    ],
}
# The same with two: the first line belongs to the dry one, or to whoever is first if both are alike
CHATS = [
    ["Somebody's eaten my sandwich.", "Was it labelled?", "It had my name on it. It had my name, and the word no.", "[laugh] Okay, but in my defence, I thought no was the filling.", "This is {next}. I'm going to the shop."],
    ["You're humming.", "I'm not humming! ... Okay, I'm humming. It's that last one, it won't leave.", "It ended a minute ago.", "Not in here it didn't. Right, quick, play me something else before it sticks.", "Fine. {next}. That'll be stuck by Thursday."],
    ["I had a day off yesterday.", "Ooh! What did you do?", "I came in to check on things.", "[laugh] That is the saddest thing you've ever told me. And you told me about the chair.", "The chair was a good day. Here's {next}."],
    ["Do you ever wonder who's actually out there?", "All the time! I think there's one person doing the washing up.", "Just the one.", "Just the one, and they've stopped, they're holding a plate. Hi! Put the plate down. This is {next}."],
]
# With both on air, the other one answers. Works after any line above.
ANSWERS = {
    "dry": {"welcome": "I'm here as well. Contractually.",
            "change": "I'll tell the band. They'll sulk."},
    "lively": {"welcome": "And I'm here to keep things cheerful!", "change": "Ooh, I'm staying up for this one!"},
}


class MockLanguage:
    name = "rules"

    def __init__(self):
        self._saved = {kind: lyrics.load(kind) for kind in ("radio", "comedy", "topic")}

    async def interpret(self, text: str, state: StationState, context: Context | None = None) -> Interpretation:
        return parse(text, state, context)

    async def write_lyrics(self, state: StationState, seconds: float, seed: int, avoid=(), band: str = "", star: str = "", taste=None) -> Lyrics:
        """A saved song, or for a listener's topic, a template built around it. Never one of `avoid`: when all have been used, there are no words."""
        rng = random.Random(seed)
        topic = rng.choice(state.topics) if state.topics else None

        def fill(text):
            text = text.replace("{topic}", topic or "")
            return re.sub(r"(?m)^[a-z]", lambda m: m[0].upper(), text)

        for kind in (["topic"] if topic else []) + ["comedy" if state.station_type is StationType.unhinged else "radio"]:
            if fresh := [s for s in self._saved[kind] if fill(s.title) not in avoid]:
                break
            topic = None
        else:
            raise ProviderError("all the stock lyrics have been used")
        song = rng.choice([s for s in fresh if state.genre in s.genres] or fresh)

        return Lyrics(title=fill(song.title), text=fill(lyrics.fit(song.text, seconds)), topic=topic)

    async def talk(self, event: DjEvent, state: StationState, details: list[str], seed: int, context: Context | None = None) -> list[Line]:
        """`details` is the list of changes, or for "unclear", what was confusing."""
        rng, cast = random.Random(seed), (context or Context()).hosts
        host, style, _ = cast[seed % len(cast)]
        about = {k: v for k, _, v in (d.partition(": ") for d in details)}
        if event == "break":
            name = re.sub(r" \([^()]*\)$", "", about.get("next", "the next one"))
            if len(cast) == 1:
                return [Line(host=host, text=rng.choice(BREAKS[style]).format(next=name))]
            order = sorted(cast, key=lambda h: h[1] != "dry")
            return [Line(host=order[i % 2][0], text=x.format(next=name)) for i, x in enumerate(rng.choice(CHATS))]
        if event == "unclear" and details:
            return [Line(host=host, text=" ".join(details))]
        # Bans matter most to the listener, so say those first
        ordered = sorted(details, key=lambda d: not d.startswith("never play"))
        if any(d.startswith("never play") for d in details):  # don't also say "less drums"
            ordered = [d for d in ordered if not (d.startswith("instruments") and "+" not in d)]
        changes = " and ".join(_spoken(d) for d in ordered[:2]) or "new sound"
        line = rng.choice(DJ_LINES[style][event]).format(
            host=host, genre="a bit of everything" if state.genre == FOR_YOU else state.genre, changes=changes[0].upper() + changes[1:])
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
