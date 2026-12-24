"""How one song becomes the next. All the rules are here: change the numbers freely.

In order:
  1. A big change of sound      -> the RJ (if there is something to say) or static
  2. Unsure of the measurements -> a jingle
  3. Nowhere free of singing    -> let the song end, then a jingle
  4. Tempo and key get along    -> blend, beats lined up
  5. Anything else              -> a jingle
Blends only ever use the parts of both songs with no singing.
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

# Blend lengths
MIN_BLEND_BARS, MAX_BLEND_BARS = 2, 8
MAX_BLEND_S = 12.0
VOCAL_MARGIN_S = 0.3     # stay this far from singing

MAX_OUTRO_S = 12.0       # leave this soon after the last word, however long the band plays on

# After a correction, how long to wait for a break in the singing before just retuning
MAX_WAIT_S = 20.0
RETUNE_FADE_S = 0.4
OUTRO_FADE_S = 3.0       # when cutting a long outro short

Kind = Literal["blend", "jingle", "static", "rj"]
NOTES = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8,
         "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11, "E#": 5, "Fb": 4, "B#": 0}


class Transition(BaseModel):
    kind: Kind
    out_at: float           # when to start leaving the old song (seconds into it)
    fade_s: float           # how long the old song takes to fade
    in_at: float            # where to start the new song
    speed: float = 1.0      # playback speed of the new song during the blend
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


def plan(old: SongAnalysis, new: SongAnalysis, *, big_change: bool = False, rj_has_line: bool = False,
         leave_after: float | None = None) -> Transition:
    """`leave_after` is set when a correction wants the old song gone from that moment on."""
    out_at, fade_s, waited = _way_out(old, leave_after)

    def cut(kind: Kind, why: str) -> Transition:
        return Transition(kind=kind, out_at=out_at, fade_s=fade_s, in_at=new.start, why=why + waited)

    if big_change:
        return cut("rj" if rj_has_line else "static", "big change of sound")
    if min(old.bpm_confidence, new.bpm_confidence) < MIN_BPM_CONFIDENCE:
        return cut("jingle", "not sure of the tempo")
    if min(old.key_confidence, new.key_confidence) < MIN_KEY_CONFIDENCE:
        return cut("jingle", "not sure of the key")
    if min(old.vocal_confidence, new.vocal_confidence) < MIN_VOCAL_CONFIDENCE:
        return cut("jingle", "not sure where the singing is")
    speed = speed_to_match(old.bpm, new.bpm)
    if abs(speed - 1) > MAX_SPEED_CHANGE:
        return cut("jingle", f"tempos too far apart ({old.bpm:.0f} and {new.bpm:.0f} BPM)")
    if key_distance(old.key, new.key) > MAX_KEY_DISTANCE:
        return cut("jingle", f"keys clash ({old.key} and {new.key})")
    return _blend(old, new, speed, leave_after) or cut("jingle", "no room to blend without singing")


def _latest_exit(old: SongAnalysis) -> float:
    """The end of the music, or sooner if the singer finished long ago."""
    if old.vocal_confidence < MIN_VOCAL_CONFIDENCE or not old.vocals or old.end - old.vocals[-1][1] <= MAX_OUTRO_S + OUTRO_FADE_S:
        return old.end
    return old.vocals[-1][1] + MAX_OUTRO_S


def _way_out(old: SongAnalysis, leave_after: float | None) -> tuple[float, float, str]:
    if leave_after is None:
        at = _latest_exit(old)
        return at, (OUTRO_FADE_S if at < old.end else 0.0), ""
    if old.vocal_confidence >= MIN_VOCAL_CONFIDENCE:
        for a, b in old.gaps(2 * VOCAL_MARGIN_S + RETUNE_FADE_S):
            at = max(a + VOCAL_MARGIN_S, leave_after)
            if at + RETUNE_FADE_S <= b and at - leave_after <= MAX_WAIT_S:
                return at, RETUNE_FADE_S, ", left in a break in the singing"
    if old.end - leave_after <= MAX_WAIT_S:
        return max(old.end, leave_after), 0.0, ", let the song finish"
    at = next((b for b in old.bars if b >= leave_after), leave_after)
    return at, RETUNE_FADE_S, ", left on the next bar"


def _blend(old: SongAnalysis, new: SongAnalysis, speed: float, leave_after: float | None) -> Transition | None:
    """The longest whole-bar overlap where neither song is singing, with bars lined up."""
    first_vocal = new.vocals[0][0] - VOCAL_MARGIN_S if new.vocals else new.end
    if not new.bars:
        return None
    in_at = new.bars[0]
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
            return Transition(kind="blend", out_at=at, fade_s=round(longest * bar_s, 3), in_at=in_at, speed=round(speed, 4),
                              why=f"{longest}-bar blend: {old.bpm:.0f} to {new.bpm:.0f} BPM, {old.key} to {new.key}")
    return None


def rj_windows(song: SongAnalysis, shortest: float = 4.0) -> list[tuple[float, float]]:
    """Where the RJ may talk over the music without talking over singing."""
    if song.vocal_confidence < MIN_VOCAL_CONFIDENCE:
        return []
    return [(a + VOCAL_MARGIN_S, b - VOCAL_MARGIN_S) for a, b in song.gaps(shortest + 2 * VOCAL_MARGIN_S)]
