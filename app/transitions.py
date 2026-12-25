"""How one song becomes the next. All the rules are here, change the numbers freely.

A crossfade: the old song plays to its end while the new one starts. The listener chooses how long.

A talk segment: the old band carries on quietly under the RJs, then the new song starts.

This file decides when to leave. app/bed.py makes the music under the talking, and players do the fades.
"""

from pydantic import BaseModel

from .analysis import SongAnalysis
from .genres import NOTE_NAMES

FADE_S = 4.0             # the usual crossfade
LONGEST_FADE_S = 12
SHORTEST_FADE_S = 0.03   # "off": just enough to avoid a click
CUTTING_IN_S = 1.0       # leaving in the middle of a song always gets at least this much
MIN_VOCAL_CONFIDENCE = 0.5
VOCAL_MARGIN_S = 0.3

MAX_OUTRO_S = 6.0        # talk segments start this soon after the last word
NO_WORDS_S = 16.0        # or this long before the end when nobody sings
MAX_WAIT_S = 8.0         # after a correction, how long to wait for a break in the singing

FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#", "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}


class Transition(BaseModel):
    out_at: float   # the old song plays up to here
    in_at: float    # the new song starts from here
    fade_s: float
    why: str


def key_distance(a: str, b: str) -> int:
    """0 = same or relative key, 1 = neighbours, up to 6 = as far apart as possible."""
    def place(key):
        note, mode = key.split()
        return (NOTE_NAMES.index(FLATS.get(note, note)) + (3 if mode == "minor" else 0)) * 7 % 12
    d = abs(place(a) - place(b))
    return min(d, 12 - d)


def last_exit(old: SongAnalysis) -> float:
    """The bar line where a song that has had its say should start to leave."""
    if old.vocal_confidence >= MIN_VOCAL_CONFIDENCE and old.vocals:
        last_word = old.vocals[-1][1]
        soonest, latest = last_word, last_word + MAX_OUTRO_S
    else:
        soonest, latest = old.end - NO_WORDS_S, old.end
    bars = [b for b in old.bars if soonest <= b <= min(latest, old.end)]
    # Before the final chord has rung out: the band is still in full swing
    return bars[0] if bars else min(max(soonest, old.start), old.end)


def early_exit(old: SongAnalysis, after: float) -> tuple[float, str]:
    """After a correction: a bar line in the next break in the singing, or simply the next bar."""
    bars = [b for b in old.bars if b >= after]
    if old.vocal_confidence >= MIN_VOCAL_CONFIDENCE:
        for b in bars:
            if b - after > MAX_WAIT_S:
                break
            if all(not (x + VOCAL_MARGIN_S < b < y - VOCAL_MARGIN_S) for x, y in old.vocals):
                return b, "left in a break in the singing"
    return (bars[0] if bars else min(after, old.end)), "left on the next bar"


def _leave(old: SongAnalysis, finish: float, after: float | None) -> tuple[float, str]:
    """When to go: at `finish`, or if a correction wants the old song gone from `after` on, before that."""
    if after is None:
        return finish, "song finished"
    if after < finish:
        early, note = early_exit(old, after)
        return min(early, finish), note
    return max(finish, min(after, old.end)), "song finished"


def plan_fade(old: SongAnalysis, new: SongAnalysis, leave_after: float | None = None, fade_s: float = FADE_S) -> Transition:
    fade = min(max(fade_s, SHORTEST_FADE_S), LONGEST_FADE_S, (old.end - old.start) / 3, (new.end - new.start) / 3)
    finish = max(old.start, old.end - fade)
    out_at, note = _leave(old, finish, leave_after)
    if out_at < finish:
        fade = max(fade, CUTTING_IN_S)
    return Transition(out_at=round(out_at, 3), in_at=round(new.start, 3), fade_s=round(fade, 3), why=f"crossfade, {note}")


def plan_talk(old: SongAnalysis, new: SongAnalysis, leave_after: float | None = None) -> Transition:
    """The RJs come in on the outro, right after the last word."""
    out_at, note = _leave(old, last_exit(old), leave_after)
    return Transition(out_at=round(out_at, 3), in_at=round(new.start, 3), fade_s=SHORTEST_FADE_S, why=f"the RJ talks, {note}")
