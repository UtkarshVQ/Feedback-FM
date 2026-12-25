"""Plays out a planned transition as audio, for previews and the blind test.

The web player (web/player.js) does the same live. Keep the two in step.
"""

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

from .analysis import SongAnalysis
from .audio import RATE, fade
from .transitions import Transition

REVERB_S = 3.5
MUFFLED_HZ = 300  # how dull the old song gets as it melts away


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


def _reverb(audio: np.ndarray) -> np.ndarray:
    """A big soft room: decaying noise, a little different in each ear."""
    rng, n = np.random.default_rng(5), int(REVERB_S * RATE)
    t = np.arange(n) / RATE
    room = rng.standard_normal((n, 2)) * np.exp(-t * 6.9 / REVERB_S)[:, None] * np.minimum(1, t / 0.02)[:, None]
    room = sosfilt(butter(1, 3500, "low", fs=RATE, output="sos"), room, axis=0)
    room /= np.sqrt((room**2).sum(axis=0))
    return np.stack([fftconvolve(audio[:, c], room[:, c]) for c in range(2)], axis=1)


def _melt(song: np.ndarray, n: int) -> np.ndarray:
    """The last n samples lose their top end and volume while the reverb takes over."""
    x = np.linspace(0, 1, n)[:, None]
    dull = sosfilt(butter(2, MUFFLED_HZ, "low", fs=RATE, output="sos"), song, axis=0)
    dry = (song * (1 - x) ** 1.5 + dull * np.sqrt(x) * (1 - x)) * np.cos(x * np.pi / 2)
    wet = _reverb(song * np.sin(x * np.pi) * 0.8)
    out = wet
    out[:n] += dry
    return out


def preview(old: np.ndarray, old_a: SongAnalysis, new: np.ndarray, new_a: SongAnalysis, t: Transition,
            around_s: float = 15) -> np.ndarray:
    """The last seconds of the old song, the transition, and the first of the new one."""
    leave, n = int(t.out_at * RATE), int(t.fade_s * RATE)
    head = old[max(0, leave - int(around_s * RATE)): leave + n] * old_a.gain
    head = np.pad(head, ((0, max(0, min(leave, int(around_s * RATE)) + n - len(head))), (0, 0)))
    tail = new[int(t.in_at * RATE):][: n + int(around_s * RATE)] * new_a.gain
    if t.kind == "blend":
        return fade(_overlap(head, change_speed(tail, t.speed), n), 0.5, 1)
    before, going = fade(head[:-n], 0.5, 0), _melt(head[-n:], n)
    rise = int(t.enter_fade_s * RATE)
    tail = tail.copy()
    tail[:rise] *= np.sin(np.linspace(0, np.pi / 2, rise))[:, None]
    at = len(before) + int(t.enter_after * RATE)
    out = np.zeros((max(len(before) + len(going), at + len(tail)), 2))
    out[: len(before)] = before
    out[len(before): len(before) + len(going)] += going
    out[at: at + len(tail)] += tail
    return fade(out[: at + len(tail)], 0, 1)


def plain_crossfade(old, old_a, new, new_a, seconds: float = 4, around_s: float = 15) -> np.ndarray:
    """What an ordinary music player does: the comparison in the blind test."""
    n = int(seconds * RATE)
    end = int(old_a.end * RATE)
    head = old[max(0, end - n - int(around_s * RATE)): end] * old_a.gain
    start = int(new_a.start * RATE)
    return fade(_overlap(head, new[start: start + n + int(around_s * RATE)] * new_a.gain, n), 0.5, 1)
