"""Makes the audio that goes between two songs. See app/transitions.py for the ideas.

A band can come in three parts (drums, the rest, bass: six channels) or as one.

Tempo and pitch changes use Rubber Band through Spotify's pedalboard (GPL licensed).
"""

import numpy as np
import pedalboard
from scipy.signal import butter, sosfiltfilt

from .analysis import SongAnalysis
from .audio import RATE
from .transitions import MAX_KEY_DISTANCE, MIN_KEY_CONFIDENCE, Transition, key_distance

BASS_HZ = 180
JOIN_S = 0.03          # tiny crossfades where audio is joined on a bar line
SING_OUT_S = 0.6       # how fast the singer fades when the glide begins
BED_DB = -15           # the band under the RJs
CALM_S = 1.5           # how long it takes to step back
MAX_LIFT_DB = 5
WEAK_DB = 9            # a bar this much quieter than usual is the song dying away: don't use it


def beat_grid(a: SongAnalysis) -> np.ndarray:
    """Every beat, filled in evenly between bar lines and carried on past both ends."""
    if len(a.bars) < 2:
        step = 60 / a.bpm
        return np.arange(a.start, a.end + step, step)
    bars = np.asarray(a.bars)
    inside = np.concatenate([np.linspace(x, y, 4, endpoint=False) for x, y in zip(bars, bars[1:])])
    step = float(np.median(np.diff(bars))) / 4
    before = np.arange(bars[0] - step, a.start - 0.01, -step)[::-1]
    after = np.arange(bars[-1], a.end + 0.01, step)
    return np.concatenate([before, inside, after])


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


def _band_bars(band: np.ndarray, a: SongAnalysis, at: float, count: int, backwards: bool) -> tuple[np.ndarray, np.ndarray]:
    """`count` bars of the band alone, as audio and beat times, starting at `at`.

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
        behind = [g for g in good if g[1] <= at + 0.05] if backwards else []
        size = next((n for n in (8, 4, 2, 1) if n <= len(behind) and n <= count), 0)
        loop = behind[-size:] if size else (ahead or good or [(at, at + step)])
        missing = count - len(ahead)
        # Finish on the end of the loop, so it leads naturally into whatever follows
        repeats = (loop * (missing // len(loop) + 1))
        ahead = ahead + repeats[-missing:] if len(repeats) % len(loop) == 0 else ahead + repeats[:missing]
    audio = _join([(band, *g) for g in ahead])
    beats, t = [], 0.0
    for x, y in ahead:
        beats += list(t + np.linspace(0, y - x, 4, endpoint=False))
        t += round(y * RATE) / RATE - round(x * RATE) / RATE
    return audio, np.array([*beats, t])


def tempo_curve(beats: int, start_bpm: float, end_bpm: float) -> np.ndarray:
    """Length in seconds of each beat: level at both ends, smooth in between."""
    x = np.clip((np.arange(beats) - 2) / max(1, beats - 5), 0, 1)
    ease = x * x * (3 - 2 * x)
    return 60 / (start_bpm * (end_bpm / start_bpm) ** ease)


def _follow(audio: np.ndarray, beats: np.ndarray, lengths: np.ndarray, bend: np.ndarray) -> np.ndarray:
    """Stretch so that each beat lasts exactly as long as asked, bending the pitch on the way."""
    n = int(lengths.sum() * RATE)
    at = np.arange(len(audio)) / RATE
    index = np.clip(np.searchsorted(beats, at, side="right") - 1, 0, len(lengths) - 1)
    speed = (np.diff(beats) / lengths)[index]
    if np.allclose(speed, 1, atol=1e-3) and not bend.any():
        out = audio
    else:
        def stretch(sound):
            return pedalboard.time_stretch(sound.astype(np.float32), RATE, stretch_factor=speed.astype(np.float64), use_long_fft_window=False,
                                           pitch_shift_in_semitones=np.interp(at, beats[:-1], bend).astype(np.float64)).T
        # The stretcher lands beats up to 20ms off. Send a click on every beat through it as
        # well, see where each one ends up, and nudge the music back by the same amount.
        clicks = np.zeros((1, len(audio)))
        for b in beats[:-1]:
            clicks[0, round(b * RATE): round(b * RATE) + 96] = 1
        out, clicks = stretch(audio.T), np.abs(stretch(clicks)[:, 0])
        want = np.concatenate([[0], np.cumsum(lengths)])[:-1]
        at_most = int(0.04 * RATE)
        landed = []
        for w in want:
            i = max(0, int(w * RATE) - at_most)
            near = clicks[i: i + 2 * at_most]
            landed.append((i + int(np.argmax(near > near.max() / 2))) / RATE if len(near) and near.max() > 0.05 else w)
        off = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(np.array(landed) - want, 1, mode="edge"), 3), axis=1)
        when = np.arange(n) / RATE
        source = np.clip((when + np.interp(when, want, off)) * RATE, 0, len(out) - 1)
        out = np.stack([np.interp(source, np.arange(len(out)), c) for c in out.T], axis=1)
    return np.pad(out[:n], ((0, max(0, n - len(out))), (0, 0)))


def _whole(band: np.ndarray) -> np.ndarray:
    return band if band.shape[1] == 2 else band[:, 0:2] + band[:, 2:4] + band[:, 4:6]


def _parts(band: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Drums, everything else, bass. A band in one piece is split at the bass."""
    if band.shape[1] == 6:
        return band[:, 0:2], band[:, 2:4], band[:, 4:6]
    low = sosfiltfilt(butter(2, BASS_HZ, "low", fs=RATE, output="sos"), band, axis=0)
    return np.zeros_like(low), band - low, low


def _smooth(p: np.ndarray, start: float, end: float) -> np.ndarray:
    """0 before `start`, 1 after `end`, eased in between."""
    x = np.clip((p - start) / (end - start), 0, 1)
    return x * x * (3 - 2 * x)


def render(old: np.ndarray, old_band: np.ndarray, old_a: SongAnalysis, new: np.ndarray, new_band: np.ndarray, new_a: SongAnalysis,
           t: Transition) -> np.ndarray:
    """The blend. `*_band` is the song without its singer (the song itself for instrumentals).

    One drummer and one bass player at a time: they swap halfway, on a bar line. Everything
    else overlaps for longer, the old song's instruments thinning out as the new ones build."""
    beats = t.bars * 4
    lengths = tempo_curve(beats, t.old_bpm, t.new_bpm)
    ease = _smooth(np.arange(beats) / beats, 0.25, 0.75)

    old_part, old_beats = _band_bars(old_band, old_a, t.out_at, t.bars, backwards=True)
    n = min(int(SING_OUT_S * RATE), len(old_part))
    sung = _cut(old, t.out_at, t.out_at + n / RATE)[:n]
    band = _whole(_cut(old_band, t.out_at, t.out_at + n / RATE)[:n])
    rest = old_part[:n, 2:4] if old_part.shape[1] == 6 else old_part[:n]
    rest += (sung - band) * np.linspace(1, 0, n)[:, None] ** 2  # let the last word ring

    new_bars = max(1, round(t.bars * new_a.bpm / t.new_bpm))
    first = t.intro_from if t.intro_from is not None else new_a.bars[0] if new_a.bars else new_a.start
    new_part, new_beats = _band_bars(new_band, new_a, first, new_bars, backwards=False)
    # Count the new song's beats in the blend's time: every other one, or halfway points, for double and half time
    new_beats = np.interp(np.linspace(0, len(new_beats) - 1, beats + 1), np.arange(len(new_beats)), new_beats)

    a = _follow(old_part, old_beats, lengths, t.bend * ease) * old_a.gain
    b = _follow(new_part, new_beats, lengths, t.bend * (ease - 1)) * new_a.gain
    n = min(len(a), len(b))
    a, b, p = _parts(a[:n]), _parts(b[:n]), np.linspace(0, 1, n)[:, None]
    half = lengths[:beats // 2].sum() / lengths.sum()
    swap = _smooth(p, half - 0.25 / t.bars, half) * np.pi / 2  # over one beat, landing on the bar line
    friends = min(old_a.key_confidence, new_a.key_confidence) >= MIN_KEY_CONFIDENCE and key_distance(old_a.key, new_a.key, t.bend) <= MAX_KEY_DISTANCE
    # Keys that might clash get much less time together
    leave = np.cos((_smooth(p, 0.2, 0.9) if friends else _smooth(p, 0.15, 0.55)) * np.pi / 2)
    arrive = np.sin((_smooth(p, 0.1, 0.8) if friends else _smooth(p, 0.45, 0.85)) * np.pi / 2)
    mix = (a[0] + a[2]) * np.cos(swap) + (b[0] + b[2]) * np.sin(swap) + a[1] * leave + b[1] * arrive
    return _steady(mix, _cut(old, t.out_at - 8, t.out_at) * old_a.gain, _cut(new, t.in_at, t.in_at + 8) * new_a.gain)


def bed(song: np.ndarray, band: np.ndarray | None, a: SongAnalysis, out_at: float, seconds: float) -> np.ndarray:
    """The song carrying on without its singer, quietly, while the RJs talk. Its last bars go round if it runs out."""
    n = int(seconds * RATE)
    if band is None:  # its own ending, then nothing: better than singing under the talking
        out = _cut(song, out_at, min(out_at + seconds, a.end))
    else:
        bar = float(np.median(np.diff(a.bars))) if len(a.bars) > 1 else 240 / a.bpm
        out = _whole(_band_bars(band, a, out_at, int(np.ceil(seconds / bar)) + 1, backwards=True)[0])
        k = min(int(SING_OUT_S * RATE), len(out))
        out[:k] += (_cut(song, out_at, out_at + k / RATE)[:k] - _whole(_cut(band, out_at, out_at + k / RATE)[:k])) * np.linspace(1, 0, k)[:, None] ** 2
    out = np.pad(out[:n], ((0, max(0, n - len(out))), (0, 0)))
    at = np.arange(n) / RATE
    down = _smooth(at, 0, CALM_S)
    gone = _smooth(at, seconds - 2.5, seconds)  # makes room for the next song
    return out * a.gain * (10 ** ((BED_DB * down - 14 * gone) / 20))[:, None]


def _steady(mix: np.ndarray, before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """A band without its singer is quieter, and two bands are louder than one. Follow the
    songs' own loudness instead, without touching the level right at the joins."""
    step = RATE // 4
    level = np.sqrt([(mix[i: i + step] ** 2).mean() for i in range(0, len(mix), step)]) + 1e-6
    wide = np.pad(level, 6, mode="edge")
    level = np.sqrt(np.convolve(wide**2, np.ones(13) / 13, "valid"))  # about three seconds: longer than a beat or a bar's accent
    first, last = (max(np.sqrt((x**2).mean()), 1e-6) if len(x) else level[0] for x in (before, after))
    want = np.geomspace(first, last, len(level))
    gain = np.clip(want / level, 0.7, 10 ** (MAX_LIFT_DB / 20))
    ends = np.minimum(1, np.minimum(np.arange(len(level)), np.arange(len(level))[::-1]) / 8)  # eased in over two seconds
    gain = 1 + (gain - 1) * ends
    out = mix * np.interp(np.arange(len(mix)), (np.arange(len(level)) + 0.5) * step, gain)[:, None]
    top = np.abs(out).max()
    return out * min(1, 0.95 / top) if top else out


def preview(old, old_band, old_a, new, new_band, new_a, t: Transition, around_s: float = 14) -> np.ndarray:
    """The end of the old song, the glide, and the start of the new one, as a player would play them."""
    glide = render(old, old_band, old_a, new, new_band, new_a, t)
    out = np.concatenate([_cut(old, max(0, t.out_at - around_s), t.out_at) * old_a.gain, glide, _cut(new, t.in_at, t.in_at + around_s) * new_a.gain])
    n = RATE // 2
    out[:n] *= np.linspace(0, 1, n)[:, None]
    out[-2 * n:] *= np.linspace(1, 0, 2 * n)[:, None]
    return out


def plain_crossfade(old, old_a, new, new_a, seconds: float = 4, around_s: float = 14) -> np.ndarray:
    """What an ordinary music player does: the comparison in the blind test."""
    n = int(seconds * RATE)
    head = _cut(old, max(0, old_a.end - seconds - around_s), old_a.end) * old_a.gain
    tail = _cut(new, new_a.start, new_a.start + seconds + around_s) * new_a.gain
    x = np.linspace(0, np.pi / 2, n)[:, None]
    return np.concatenate([head[:-n], head[-n:] * np.cos(x) + tail[:n] * np.sin(x), tail[n:]])
