"""The music under the RJs: the old song carries on without its singer, quietly, while they talk."""

import numpy as np
from scipy.signal import butter, sosfilt

from .analysis import SongAnalysis
from .audio import RATE

MUFFLE_HZ = 1400       # above this the band mostly disappears under the RJs
JOIN_S = 0.03          # tiny crossfades where audio is joined on a bar line
SING_OUT_S = 0.6       # how fast the singer fades
BED_DB = -15
CALM_S = 1.5           # how long the band takes to step back
WEAK_DB = 9            # a bar this much quieter than usual is the song dying away: don't use it


def _cut(audio: np.ndarray, start: float, end: float) -> np.ndarray:
    """Audio between two times, with silence where there is none."""
    i, j = round(start * RATE), round(end * RATE)
    piece = audio[max(0, i): max(0, j)]
    return np.pad(piece, ((max(0, -i), max(0, j - max(i, 0) - len(piece))), (0, 0)))  # always a copy


def _join(pieces: list[tuple[np.ndarray, float, float]]) -> np.ndarray:
    """Join (song, start, end) pieces. The crossfade happens just before each join, so the
    first beat of the new piece keeps its punch."""
    n = int(JOIN_S * RATE)
    x = np.linspace(0, np.pi / 2, n)[:, None]
    song, start, end = pieces[0]
    out = [_cut(song, start, end)]
    for (before, _, stopped), (song, start, end) in zip(pieces, pieces[1:]):
        if not (song is before and abs(start - stopped) < 1e-6) and len(out[-1]) >= n:
            lead_in = _cut(song, start - n / RATE, start)[-n:]
            out[-1][-n:] = out[-1][-n:] * np.cos(x) + np.pad(lead_in, ((n - len(lead_in), 0), (0, 0))) * np.sin(x)
        out.append(_cut(song, start, end))
    return np.concatenate(out)


def _level(audio: np.ndarray) -> float:
    return 10 * np.log10(float((audio**2).mean()) + 1e-10) if len(audio) else -100.0


def _spectrum(mono: np.ndarray, t: float, n: int = 4096) -> np.ndarray:
    """How strong each band of pitches is at this moment, in tens of dB."""
    piece = mono[max(0, int(t * RATE)):][:n]
    power = np.abs(np.fft.rfft(np.pad(piece, (0, n - len(piece))) * np.hanning(n))) ** 2
    bins = np.clip((np.geomspace(60, 9000, 37) / RATE * n).astype(int), 1, n // 2)
    return np.array([np.log10(power[a: max(a + 1, b)].sum() + 1e-6) for a, b in zip(bins, bins[1:])])


def _fits(band: np.ndarray, grid: list[tuple[float, float]]) -> np.ndarray:
    """How well bar j follows bar i, for every two bars: 1 and more is natural, 0 and less is not.

    It does if the bar before j sounds like i, and if the sound does not leap from the end of i to the start of j."""
    mono = band.mean(axis=1)
    whole = np.array([np.ravel([_spectrum(mono, t) for t in np.linspace(x, y, 9)[:-1]]) for x, y in grid])
    whole -= whole.mean(axis=0)
    whole -= whole.mean(axis=1, keepdims=True)
    whole /= np.linalg.norm(whole, axis=1, keepdims=True) + 1e-9
    alike = np.full((len(grid), len(grid)), -1.0)
    alike[:, 1:] = (whole @ whole.T)[:, :-1]
    ends, starts = np.array([_spectrum(mono, y - 0.35, 15435) for _, y in grid]), np.array([_spectrum(mono, x, 15435) for x, _ in grid])
    leap = np.abs(ends[:, None] - starts[None]).mean(axis=2)
    usual = np.diag(leap, 1)
    return alike - (leap - np.median(usual)) / (np.std(usual) + 0.05) * 0.4 if len(usual) else alike


def _route(good: list[bool], fits: np.ndarray, first: int, count: int) -> list[int]:
    """Which bars to play: straight on for as long as the song does, and then from the place that follows most naturally."""
    route, jumps = [], []
    runs = [next((k for k in range(j, len(good)) if not good[k]), len(good)) - j for j in range(len(good))]
    i = first
    while len(route) < count:
        if i < len(good) and good[i]:
            route.append(i)
            i += 1
            continue
        choices = []
        for early in range(max(1, min(3, len(route)))):  # leaving a bar or two before the end may fit better
            last = route[-1 - early] if route else min(first, len(good)) - 1
            for j in range(len(good)):
                if runs[j] and last >= 0 and j != last + 1:
                    room = min(runs[j], 6, count - len(route) + early) / min(6, count - len(route) + early)
                    choices.append((fits[last, j] + 1.2 * room - 0.6 * jumps.count(j) - 0.1 * early, -early, j))
        if not choices:  # nothing but quiet bars
            return (route or [max(0, min(first, len(good) - 1))]) * count
        _, early, i = max(choices)
        route = route[:early] if early else route
        jumps.append(i)
    return route[:count]


def _band_bars(band: np.ndarray, a: SongAnalysis, at: float, count: int) -> np.ndarray:
    """`count` bars of the band alone, starting at `at` and carrying on as the song does.

    If the song dies away or runs out, it goes on from an earlier bar that fits."""
    bars = np.asarray(a.bars)
    step = float(np.median(np.diff(bars))) if len(bars) > 1 else 240 / a.bpm
    grid = [(x, y) for x, y in zip(bars, bars[1:])] or [(a.start + i * step, a.start + (i + 1) * step) for i in range(max(1, int((a.end - a.start) / step)))]
    if a.end - grid[-1][1] >= step * 0.9:
        grid.append((grid[-1][1], grid[-1][1] + step))
    # Between two bars the talk may start anywhere: play up to the next bar line first
    first = next((i for i, g in enumerate(grid) if g[0] >= at - 0.05), len(grid))
    levels = [_level(_cut(band, x, y)) for x, y in grid]
    good = [v > np.median(levels) - WEAK_DB for v in levels]
    lead_in = [(band, at, grid[first][0])] if first < len(grid) and 0.05 < grid[first][0] - at < step * 1.5 else [(band, at, grid[-1][1])] if first == len(grid) and grid[-1][1] - at > 0.2 else []
    return _join([*lead_in, *((band, *grid[i]) for i in _route(good, _fits(band, grid), first, count))])


def _muffled(audio: np.ndarray) -> np.ndarray:
    """As if through a wall, which leaves room for a voice."""
    return sosfilt(butter(2, MUFFLE_HZ, fs=RATE, output="sos"), audio, axis=0)


def _smooth(t: np.ndarray, start: float, end: float) -> np.ndarray:
    """0 before `start`, 1 after `end`, eased in between."""
    x = np.clip((t - start) / (end - start), 0, 1)
    return x * x * (3 - 2 * x)


def bed(song: np.ndarray, band: np.ndarray | None, a: SongAnalysis, out_at: float, seconds: float) -> np.ndarray:
    """The song carrying on without its singer, quietly, while the RJs talk."""
    n = int(seconds * RATE)
    if band is not None and band.shape[1] == 6:  # saved by an older version, in three parts
        band = band[:, 0:2] + band[:, 2:4] + band[:, 4:6]
    if band is None:  # its own ending, then nothing: better than singing under the talking
        out = _cut(song, out_at, min(out_at + seconds, a.end))
    else:
        bar = float(np.median(np.diff(a.bars))) if len(a.bars) > 1 else 240 / a.bpm
        out = _band_bars(band, a, out_at, int(np.ceil(seconds / bar)) + 1)
        k = min(int(SING_OUT_S * RATE), len(out))
        out[:k] += (_cut(song, out_at, out_at + k / RATE)[:k] - _cut(band, out_at, out_at + k / RATE)[:k]) * np.linspace(1, 0, k)[:, None] ** 2
    out = np.pad(out[:n], ((0, max(0, n - len(out))), (0, 0)))
    at = np.arange(n) / RATE
    down = _smooth(at, 0, CALM_S)
    out = out + (_muffled(out) - out) * (0.8 * down)[:, None]
    gone = _smooth(at, seconds - 2.5, seconds)  # makes room for the next song
    return out * a.gain * (10 ** ((BED_DB * down - 14 * gone) / 20))[:, None]
