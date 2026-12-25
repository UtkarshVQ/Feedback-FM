"""How one song becomes the next. All the rules are here, change the numbers freely.

A crossfade: the old song plays to its end while the new one starts.

A blend (experimental): for a few bars the singer drops out and both bands play the same
beat. It starts at the old song's tempo and key and arrives at the new one's, while the
instruments hand over one by one.

A talk segment: the old band carries on quietly under the RJs, then the new song starts.

This file decides when to leave, where to arrive and how far to bend. app/glide.py
makes the audio. Players just play: old song, join, new song.
"""

import math

from pydantic import BaseModel

from .analysis import SongAnalysis
from .genres import NOTE_NAMES
from .models import StationState

FADE_S = 4.0
GLIDE_S = 16.0           # roughly how long a blend lasts, rounded to whole bars
BAR_CHOICES = (4, 6, 8, 12)
MIN_KEY_CONFIDENCE = 0.15  # below this, don't bend the pitch on a guess
MAX_KEY_DISTANCE = 1     # steps around the circle of fifths that sound fine together
MAX_BEND = 3             # semitones
HALF_TIME_COST = 0.3     # only count in half or double time when that is clearly closer
MIN_VOCAL_CONFIDENCE = 0.5
VOCAL_MARGIN_S = 0.3

MAX_OUTRO_S = 6.0        # start leaving this soon after the last word
MAX_WAIT_S = 8.0         # after a correction, how long to wait for a break in the singing

FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#", "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}


class Transition(BaseModel):
    out_at: float            # the old song plays up to here
    in_at: float             # the new song carries on from here after the glide
    bars: int                # length of the blend, 0 for anything else
    intro_from: float | None  # the new song's own intro starts here in the glide, or None to loop its opening bars
    old_bpm: float
    new_bpm: float           # half or double the new song's tempo if that is closer
    bend: int = 0            # semitones the glide moves by, so the keys meet
    why: str

    @property
    def seconds(self) -> float:
        """About how long the glide lasts."""
        return self.bars * 480 / (self.old_bpm + self.new_bpm)


def pitch(note: str) -> int:
    return NOTE_NAMES.index(FLATS.get(note, note))


def key_distance(a: str, b: str, bend: int = 0) -> int:
    """0 = same or relative key, 1 = neighbours, up to 6 = as far apart as possible."""
    def place(key, shift=0):
        note, mode = key.split()
        return (pitch(note) + shift + (3 if mode == "minor" else 0)) * 7 % 12
    d = abs(place(a, bend) - place(b))
    return min(d, 12 - d)


def bend_between(old: SongAnalysis, new: SongAnalysis) -> int:
    """The smallest pitch change that brings the old key next to the new one."""
    if min(old.key_confidence, new.key_confidence) < MIN_KEY_CONFIDENCE:
        return 0
    for size in range(MAX_BEND + 1):
        for bend in (size, -size):
            if key_distance(old.key, new.key, bend) <= MAX_KEY_DISTANCE:
                return bend
    return 0


def meeting_tempo(old_bpm: float, new_bpm: float) -> float:
    """The new tempo as the old song's beat would count it: 87 and 174 are the same beat."""
    return new_bpm * min((0.5, 1, 2), key=lambda f: abs(math.log2(new_bpm * f / old_bpm)) + (0 if f == 1 else HALF_TIME_COST))


def is_big_change(old: StationState, new: StationState) -> bool:
    return old.genre != new.genre or old.has_vocals != new.has_vocals


def last_exit(old: SongAnalysis) -> float:
    """The bar line where a song that has had its say should start to leave."""
    if old.vocal_confidence >= MIN_VOCAL_CONFIDENCE and old.vocals:
        last_word = old.vocals[-1][1]
        soonest, latest = last_word, last_word + MAX_OUTRO_S
    else:
        soonest, latest = old.end - GLIDE_S, old.end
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


def _plain(old: SongAnalysis, new: SongAnalysis, out_at: float, why: str) -> Transition:
    return Transition(out_at=round(out_at, 3), in_at=round(new.start, 3), bars=0, intro_from=None, old_bpm=round(old.bpm, 2), new_bpm=round(new.bpm, 2), why=why)


def plan_fade(old: SongAnalysis, new: SongAnalysis, leave_after: float | None = None) -> Transition:
    out_at, note = _leave(old, max(old.start, old.end - FADE_S), leave_after)
    return _plain(old, new, out_at, f"crossfade, {note}")


def plan_talk(old: SongAnalysis, new: SongAnalysis, leave_after: float | None = None) -> Transition:
    """The RJs come in on the outro, right after the last word."""
    out_at, note = _leave(old, last_exit(old), leave_after)
    return _plain(old, new, out_at, f"the RJ talks, {note}")


def plan(old: SongAnalysis, new: SongAnalysis, leave_after: float | None = None) -> Transition:
    """`leave_after` is set when a correction wants the old song gone from that moment on."""
    out_at, note = _leave(old, last_exit(old), leave_after)

    target = meeting_tempo(old.bpm, new.bpm)
    bar_s = 240 * 2 / (old.bpm + target)
    bars = min(BAR_CHOICES, key=lambda n: abs(n * bar_s - GLIDE_S))
    # In half or double time, two of one song's bars are one of the other's
    new_bars = round(bars * new.bpm / target)

    first_word = new.vocals[0][0] - VOCAL_MARGIN_S if new.vocals and new.vocal_confidence >= MIN_VOCAL_CONFIDENCE else new.end
    before_singing = [i for i, b in enumerate(new.bars) if b <= first_word]
    if first_word == new.end:  # nobody sings: glide over its opening bars, not its whole length
        before_singing = before_singing[: new_bars + 1]
    if before_singing and before_singing[-1] >= new_bars:  # a real intro, long enough to use as it is
        arrive = before_singing[-1]
        intro_from, in_at = new.bars[arrive - new_bars], new.bars[arrive]
    else:  # sing straight away: its band plays the opening bars once without the singer, then the song starts
        intro_from, in_at = None, new.bars[0] if new.bars else new.start
        if new.vocals and new.vocals[0][0] < in_at:  # don't lose words sung just before the first bar line
            in_at = new.start
    return Transition(out_at=round(out_at, 3), in_at=round(in_at, 3), bars=bars, intro_from=intro_from, old_bpm=round(old.bpm, 2),
                      new_bpm=round(target, 2), bend=bend_between(old, new),
                      why=f"{old.bpm:.0f} to {new.bpm:.0f} BPM, {old.key} to {new.key}, {note}")
