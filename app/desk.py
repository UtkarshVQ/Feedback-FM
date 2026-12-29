"""What a radio microphone and desk do to a voice: less rumble, more body and presence, even loudness. And a way to slow it down."""

import numpy as np
from scipy.signal import lfilter


def _shape(rate: int, at: float, gain_db: float, q: float, kind: str) -> tuple[list[float], list[float]]:
    """One of the usual equaliser curves (Robert Bristow-Johnson's audio cookbook)."""
    a, w = 10 ** (gain_db / 40), 2 * np.pi * at / rate
    c, alpha = np.cos(w), np.sin(w) / (2 * q)
    if kind == "peak":
        return [1 + alpha * a, -2 * c, 1 - alpha * a], [1 + alpha / a, -2 * c, 1 - alpha / a]
    root = 2 * np.sqrt(a) * alpha  # a low shelf
    return ([a * ((a + 1) - (a - 1) * c + root), 2 * a * ((a - 1) - (a + 1) * c), a * ((a + 1) - (a - 1) * c - root)],
            [(a + 1) + (a - 1) * c + root, -2 * ((a - 1) + (a + 1) * c), (a + 1) + (a - 1) * c - root])


def equalise(x: np.ndarray, rate: int) -> np.ndarray:
    k = np.tan(np.pi * 75 / rate)
    for b, a in (([1 / (1 + k), -1 / (1 + k)], [1, (k - 1) / (k + 1)]), _shape(rate, 180, 2, .5 ** .5, "shelf"), _shape(rate, 3200, 2, .8, "peak")):
        x = lfilter(np.asarray(b) / a[0], np.asarray(a) / a[0], x)
    return x


def compress(x: np.ndarray, rate: int, threshold_db: float = -24, ratio: float = 3, attack_s: float = .004, release_s: float = .12) -> np.ndarray:
    """Turn the loud parts down. The loudness is followed a millisecond at a time, which nobody can hear the steps of."""
    step = rate // 1000
    peaks = np.abs(np.pad(x, (0, -len(x) % step))).reshape(-1, step).max(axis=1)
    up, down, level, levels = np.exp(-.001 / attack_s), np.exp(-.001 / release_s), 0., np.empty(len(peaks))
    for i, p in enumerate(peaks):
        keep = up if p > level else down
        level = levels[i] = keep * level + (1 - keep) * p
    gain = np.maximum(levels / 10 ** (threshold_db / 20), 1) ** (1 / ratio - 1)
    return x * np.interp(np.arange(len(x)), (np.arange(len(gain)) + .5) * step, gain)


def slowed(x: np.ndarray, rate: int, times: float) -> np.ndarray:
    """The same voice at the same pitch, `times` as long: short pieces laid a little further apart, each moved to where its waves line up."""
    size = int(rate * .04) // 2 * 2
    hop, reach = size // 2, int(rate * .012)
    window = np.hanning(size + 1)[:-1].astype(np.float32)
    x = np.pad(x.astype(np.float32), (hop, size + 2 * reach + hop))
    count = int((len(x) - size - 2 * reach) * times / hop) - 1
    out, last = np.zeros(count * hop + size, np.float32), 0
    for i in range(count):
        want = int(i * hop / times)
        if i:
            like = x[last + hop: last + hop + size]  # what would have come next
            lo = max(0, want - reach)
            field = x[lo: want + reach + size]
            match = np.correlate(field, like, "valid")
            power = np.sqrt(np.convolve(field ** 2, np.ones(size, np.float32), "valid")[:len(match)] + 1e-6)
            want = lo + int(np.argmax(match / power))
        last = want
        out[i * hop: i * hop + size] += x[want: want + size] * window
    return out[hop: hop + int((len(x) - size - 2 * reach - 2 * hop) * times)]
