"""Plays out a planned transition as audio, for previews and the blind test.

The web player does the same live. Keep the two in step.
"""

import numpy as np

from .analysis import SongAnalysis
from .audio import RATE, fade
from .transitions import Transition

GAP_S = 0.15  # breath between the song and a jingle or static


def change_speed(audio: np.ndarray, speed: float) -> np.ndarray:
    if abs(speed - 1) < 1e-4:
        return audio
    at = np.arange(0, len(audio) - 1, speed)
    return np.stack([np.interp(at, np.arange(len(audio)), audio[:, c]) for c in range(audio.shape[1])], axis=1)


def _overlap(out: np.ndarray, into: np.ndarray, n: int) -> np.ndarray:
    """Equal-power crossfade of the last n samples of `out` with the first n of `into`."""
    n = min(n, len(out), len(into))
    if not n:
        return np.concatenate([out, into])
    x = np.linspace(0, np.pi / 2, n)[:, None]
    return np.concatenate([out[:-n], out[-n:] * np.cos(x) + into[:n] * np.sin(x), into[n:]])


def preview(old: np.ndarray, old_a: SongAnalysis, new: np.ndarray, new_a: SongAnalysis, t: Transition,
            effect: np.ndarray | None = None, around_s: float = 15) -> np.ndarray:
    """The last seconds of the old song, the transition, and the first of the new one."""
    leave, arrive = int(t.out_at * RATE), int(t.in_at * RATE)
    n = int(t.fade_s * RATE)
    head = old[max(0, leave - int(around_s * RATE)): leave + n] * old_a.gain
    tail = new[arrive: arrive + n + int(around_s * RATE)] * new_a.gain
    if t.kind == "blend":
        return fade(_overlap(head, change_speed(tail, t.speed), n), 0.5, 1)
    head = fade(head, 0.5, max(t.fade_s, 0.05))
    if effect.ndim == 1:
        effect = np.stack([effect, effect], axis=1)
    quiet = np.zeros((int(GAP_S * RATE), 2))
    return fade(np.concatenate([head, quiet, _overlap(effect, tail, int(0.3 * RATE))]), 0, 1)


def plain_crossfade(old, old_a, new, new_a, seconds: float = 4, around_s: float = 15) -> np.ndarray:
    """What an ordinary music player does: the comparison in the blind test."""
    n = int(seconds * RATE)
    end = int(old_a.end * RATE)
    head = old[max(0, end - n - int(around_s * RATE)): end] * old_a.gain
    start = int(new_a.start * RATE)
    return fade(_overlap(head, new[start: start + n + int(around_s * RATE)] * new_a.gain, n), 0.5, 1)
