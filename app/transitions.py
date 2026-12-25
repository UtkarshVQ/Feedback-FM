"""How one song becomes the next. All the rules are here: change the numbers freely.

There are two ways, and no sound effects, silence or hard cuts:

  blend  Tempo and key get along and we are sure of both: the songs overlap for a
         few bars with their beats lined up.
  wash   Anything else: the old song melts into its own reverb, losing its beat,
         while the new one rises underneath.

Both start where nobody is singing. The one exception is a correction with no
break in the singing coming up soon: then the wash starts on the next bar.
"""

from typing import Literal

from pydantic import BaseModel

from .analysis import SongAnalysis
from .models import StationState

# What counts as sure enough to line songs up
MIN_BPM_CONFIDENCE = 0.6
MIN_KEY_CONFIDENCE = 0.2
MIN_VOCAL_CONFIDENCE = 0.5

# What counts as compatible
MAX_SPEED_CHANGE = 0.03  # the new song may be sped up or slowed by 3%: about half a semitone
MAX_KEY_DISTANCE = 1     # steps around the circle of fifths

# What counts as a big change
BIG_TEMPO_CHANGE = 0.12

# Blends
MIN_BLEND_BARS, MAX_BLEND_BARS = 2, 8
MAX_BLEND_S = 12.0
VOCAL_MARGIN_S = 0.3     # stay this far from singing

# Washes
WASH_S = 6.0             # how long the old song takes to melt away
MIN_WASH_S = 2.0
NEW_ENTERS = 0.35        # how far into the wash the new song starts to rise

MAX_OUTRO_S = 12.0       # leave this soon after the last word, however long the band plays on
MAX_INTRO_S = 12.0       # skip into a long intro, so the singing starts within this time

# After a correction, how long to wait for a break in the singing
MAX_WAIT_S = 20.0

Kind = Literal["blend", "wash"]
NOTES = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8,
         "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11, "E#": 5, "Fb": 4, "B#": 0}


class Transition(BaseModel):
    kind: Kind
    out_at: float           # when to start leaving the old song (seconds into it)
    fade_s: float           # how long the old song takes to go
    in_at: float            # where to start the new song
    enter_after: float = 0  # seconds after out_at that the new song starts
    enter_fade_s: float     # how long the new song takes to reach full volume
    speed: float = 1.0      # playback speed of the new song
    why: str                # shown in the log and on the player


def key_distance(a: str, b: str) -> int:
    """0 = same or relative key, 1 = neighbours, up to 6 = as far apart as possible."""
    def place(key):
        note, mode = key.split()
        return (NOTES[note] + (3 if mode == "minor" else 0)) * 7 % 12
    d = abs(place(a) - place(b))
    return min(d, 12 - d)


def is_big_change(old: StationState, new: StationState) -> bool:
    return old.genre != new.genre or old.has_vocals != new.has_vocals or abs(new.bpm / old.bpm - 1) > BIG_TEMPO_CHANGE


def speed_to_match(old_bpm: float, new_bpm: float) -> float:
    """Speed for the new song. Half and double time count as matching."""
    return min((old_bpm * f / new_bpm for f in (0.5, 1, 2)), key=lambda s: abs(s - 1))


def plan(old: SongAnalysis, new: SongAnalysis, *, big_change: bool = False, leave_after: float | None = None) -> Transition:
    """`leave_after` is set when a correction wants the old song gone from that moment on."""
    why = _why_not_blend(old, new, big_change)
    if why is None:
        if blend := _blend(old, new, speed_to_match(old.bpm, new.bpm), leave_after):
            return blend
        why = "no room to blend without singing"
    return _wash(old, new, why, leave_after)


def _why_not_blend(old: SongAnalysis, new: SongAnalysis, big_change: bool) -> str | None:
    if big_change:
        return "big change of sound"
    if min(old.bpm_confidence, new.bpm_confidence) < MIN_BPM_CONFIDENCE:
        return "not sure of the tempo"
    if min(old.key_confidence, new.key_confidence) < MIN_KEY_CONFIDENCE:
        return "not sure of the key"
    if min(old.vocal_confidence, new.vocal_confidence) < MIN_VOCAL_CONFIDENCE:
        return "not sure where the singing is"
    if abs(speed_to_match(old.bpm, new.bpm) - 1) > MAX_SPEED_CHANGE:
        return f"tempos too far apart ({old.bpm:.0f} and {new.bpm:.0f} BPM)"
    if key_distance(old.key, new.key) > MAX_KEY_DISTANCE:
        return f"keys clash ({old.key} and {new.key})"
    return None


def way_in(new: SongAnalysis) -> float:
    """Where to start a song: its beginning, or a bar line further in if the intro is long."""
    if new.vocal_confidence < MIN_VOCAL_CONFIDENCE or not new.vocals or new.vocals[0][0] - new.start <= MAX_INTRO_S:
        return new.start
    first_word = new.vocals[0][0]
    return next((b for b in new.bars if first_word - MAX_INTRO_S <= b < first_word - VOCAL_MARGIN_S), new.start)


def _wash(old: SongAnalysis, new: SongAnalysis, why: str, leave_after: float | None) -> Transition:
    sure = old.vocal_confidence >= MIN_VOCAL_CONFIDENCE
    if leave_after is None:
        last_word = old.vocals[-1][1] if sure and old.vocals else old.start
        out_at = max(min(_latest_exit(old), old.end - WASH_S), min(last_word, old.end - MIN_WASH_S))
    else:
        out_at, note = _break_soon(old, leave_after) if sure else (None, "")
        if out_at is None:
            out_at, note = next((b for b in old.bars if b >= leave_after), leave_after), "on the next bar"
        why += f", left {note}"
    fade_s = min(WASH_S, max(MIN_WASH_S, old.end - out_at))
    enter_after = fade_s * NEW_ENTERS
    return Transition(kind="wash", out_at=round(out_at, 3), fade_s=round(fade_s, 3), in_at=way_in(new), enter_after=round(enter_after, 3),
                      enter_fade_s=round(fade_s - enter_after, 3), why=why)


def _break_soon(old: SongAnalysis, leave_after: float) -> tuple[float | None, str]:
    for a, b in old.gaps(1.0):
        at = max(a + VOCAL_MARGIN_S, leave_after)
        if at < b and at - leave_after <= MAX_WAIT_S:
            return at, "in a break in the singing"
    return None, ""


def _latest_exit(old: SongAnalysis) -> float:
    """The end of the music, or sooner if the singer finished long ago."""
    if old.vocal_confidence < MIN_VOCAL_CONFIDENCE or not old.vocals:
        return old.end
    return min(old.end, old.vocals[-1][1] + MAX_OUTRO_S)


def _blend(old: SongAnalysis, new: SongAnalysis, speed: float, leave_after: float | None) -> Transition | None:
    """The longest whole-bar overlap where neither song is singing, with bars lined up."""
    first_vocal = new.vocals[0][0] - VOCAL_MARGIN_S if new.vocals else new.end
    if not new.bars:
        return None
    earliest = way_in(new)
    in_at = next((b for b in new.bars if b >= earliest), new.bars[0])
    intro = (first_vocal - in_at) / speed
    gaps = old.gaps()
    if leave_after is None:
        gaps = [g for g in gaps if g[1] == old.end]  # play the whole song, leave in the outro
        gaps = [(a, min(b, _latest_exit(old) + VOCAL_MARGIN_S)) for a, b in gaps]
    for a, b in gaps:
        # The gap's end is the end of the music or the start of singing
        a = a + VOCAL_MARGIN_S if a > old.start else a
        b = b - VOCAL_MARGIN_S if b < old.end else b
        bars = [t for t in old.bars if a <= t <= b and (leave_after is None or t >= leave_after)]
        if leave_after is not None and bars and bars[0] - leave_after > MAX_WAIT_S:
            break
        bar_s = 4 * 60 / old.bpm
        # Leaving late keeps more of the song; leaving early reacts to the listener
        options = [(count, t) for t in bars for count in range(MIN_BLEND_BARS, MAX_BLEND_BARS + 1)
                   if count * bar_s <= min(b - t + 0.1, intro + 0.1, MAX_BLEND_S)]
        if options:
            longest = max(c for c, _ in options)
            times = [t for c, t in options if c == longest]
            at = max(times) if leave_after is None else min(times)
            return Transition(kind="blend", out_at=at, fade_s=round(longest * bar_s, 3), in_at=in_at,
                              enter_fade_s=round(longest * bar_s, 3), speed=round(speed, 4),
                              why=f"{longest}-bar blend: {old.bpm:.0f} to {new.bpm:.0f} BPM, {old.key} to {new.key}")
    return None


def rj_windows(song: SongAnalysis, shortest: float = 4.0) -> list[tuple[float, float]]:
    """Where the RJ may talk over the music without talking over singing."""
    if song.vocal_confidence < MIN_VOCAL_CONFIDENCE:
        return []
    return [(a + VOCAL_MARGIN_S, b - VOCAL_MARGIN_S) for a, b in song.gaps(shortest + 2 * VOCAL_MARGIN_S)]
