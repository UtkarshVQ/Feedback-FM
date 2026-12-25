"""The music under the RJs: the old song carries on without its singer, quietly, while they talk."""

import numpy as np

from .analysis import SongAnalysis
from .audio import RATE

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


def _band_bars(band: np.ndarray, a: SongAnalysis, at: float, count: int) -> np.ndarray:
    """`count` bars of the band alone, starting at `at`.

    If the song dies away or runs out, bars from just before `at` are looped.
    """
    bars = np.asarray(a.bars)
    step = float(np.median(np.diff(bars))) if len(bars) > 1 else 240 / a.bpm
    grid = [(x, y) for x, y in zip(bars, bars[1:])] or [(a.start + i * step, a.start + (i + 1) * step) for i in range(int((a.end - a.start) / step))]
    usual = np.median([_level(_cut(band, x, y)) for x, y in grid]) if grid else -20
    good = [g for g in grid if _level(_cut(band, *g)) > usual - WEAK_DB] or grid
    ahead = []
    for g in grid:
        if g[0] >= at - 0.05:
            if g not in good:
                break
            ahead.append(g)
    ahead = ahead[:count]
    if len(ahead) < count:
        behind = [g for g in good if g[1] <= at + 0.05]
        size = next((n for n in (8, 4, 2, 1) if n <= len(behind) and n <= count), 0)
        loop = behind[-size:] if size else (ahead or good or [(at, at + step)])
        missing = count - len(ahead)
        # Finish on the end of the loop, so it leads naturally into whatever follows
        repeats = (loop * (missing // len(loop) + 1))
        ahead = ahead + repeats[-missing:] if len(repeats) % len(loop) == 0 else ahead + repeats[:missing]
    return _join([(band, *g) for g in ahead])


def _smooth(t: np.ndarray, start: float, end: float) -> np.ndarray:
    """0 before `start`, 1 after `end`, eased in between."""
    x = np.clip((t - start) / (end - start), 0, 1)
    return x * x * (3 - 2 * x)


def bed(song: np.ndarray, band: np.ndarray | None, a: SongAnalysis, out_at: float, seconds: float) -> np.ndarray:
    """The song carrying on without its singer, quietly, while the RJs talk. Its last bars go round if it runs out."""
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
    gone = _smooth(at, seconds - 2.5, seconds)  # makes room for the next song
    return out * a.gain * (10 ** ((BED_DB * down - 14 * gone) / 20))[:, None]
