"""Listens to a finished song and measures what it really is.

The music model is asked for a tempo and key but often drifts, so transitions
use these measurements, each with a confidence from 0 (guess) to 1 (sure).
"""

import re

import librosa
import numpy as np
from pydantic import BaseModel
from scipy.signal import lfilter

from .audio import RATE

SR, HOP = 22_050, 512
PART_S = 5
TARGET_LUFS, PEAK_CEILING = -18.0, 0.89  # any louder and quiet songs would clip
NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# How often each note of the scale turns up in major and minor music (Krumhansl-Kessler)
PROFILES = {"major": [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
            "minor": [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]}


class LyricLine(BaseModel):
    text: str
    start: float
    end: float


class SongAnalysis(BaseModel):
    seconds: float
    start: float  # where sound begins and ends, ignoring silence
    end: float
    loudness_lufs: float
    gain: float  # multiply by this so every song is equally loud
    bpm: float
    bpm_confidence: float
    bars: list[float]  # start time of each bar
    key: str
    key_confidence: float
    vocals: list[tuple[float, float]]
    vocal_confidence: float  # 0 = no idea where the singing is
    lyrics: list[LyricLine] = []
    parts: dict[str, list[float]] = {}  # how clearly each instrument is heard, 0 to 1, every PART_S seconds
    looping: float  # share of the song that just repeats the bars before it

    def gaps(self, shortest: float = 0) -> list[tuple[float, float]]:
        """Stretches with music but no singing: intro, breaks and outro."""
        edges = [self.start, *(t for span in self.vocals for t in span), self.end]
        return [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a > max(shortest, 0.05)]


def sound_edges(audio: np.ndarray, threshold_db: float = -50) -> tuple[float, float]:
    loud = np.flatnonzero(np.abs(audio).max(axis=1) > 10 ** (threshold_db / 20))
    return (loud[0] / RATE, (loud[-1] + 1) / RATE) if len(loud) else (0.0, 0.0)


def loudness(audio: np.ndarray) -> float:
    """Loudness as people hear it (ITU-R BS.1770, the standard radio uses)."""
    x = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], audio, axis=0)
    x = lfilter([1, -2, 1], [1, -1.99004745483398, 0.99007225036621], x, axis=0)
    step, size = RATE // 10, 4 * RATE // 10
    total = np.concatenate([[0], np.cumsum((x**2).sum(axis=1))])
    starts = np.arange(0, max(1, len(x) - size + 1), step)
    power = (total[np.minimum(starts + size, len(x))] - total[starts]) / size + 1e-12
    level = -0.691 + 10 * np.log10(power)
    kept = power[level > -70]
    if not len(kept):
        return -70.0
    relative = -0.691 + 10 * np.log10(kept.mean()) - 10
    return float(-0.691 + 10 * np.log10(kept[-0.691 + 10 * np.log10(kept) > relative].mean()))


def _tempo(onset: np.ndarray, expected: float | None):
    """Tempo, confidence and beat times."""
    start_bpm = expected or 120
    _, beats = librosa.beat.beat_track(onset_envelope=onset, sr=SR, hop_length=HOP, start_bpm=start_bpm, units="time")
    if len(beats) < 8:
        return start_bpm, 0.0, beats
    # A straight line through the beats gives a far finer tempo than any single gap
    n = np.arange(len(beats))
    period, offset = np.polyfit(n, beats, 1)
    wobble = np.abs(beats - (period * n + offset)).mean() / period
    steady = float(np.clip(1 - wobble / 0.25, 0, 1))
    # Do the two halves of the song agree when measured on their own?
    half = len(onset) // 2
    tempos = [float(librosa.feature.tempo(onset_envelope=part, sr=SR, hop_length=HOP, start_bpm=start_bpm)[0])
              for part in (onset[:half], onset[half:])]
    bpm = 60 / period
    agree = np.mean([min(abs(t * f / bpm - 1) for f in (0.5, 1, 2)) < 0.04 for t in tempos])
    # Are the beats where the hits are?
    at = np.clip(librosa.time_to_frames(beats, sr=SR, hop_length=HOP), 1, len(onset) - 2)
    hit = np.maximum.reduce([onset[at - 1], onset[at], onset[at + 1]]).mean() / (onset.mean() + 1e-9)
    strong = float(np.clip((hit - 1) / 1.5, 0, 1))
    return float(bpm), round(float(steady * (0.4 + 0.6 * agree) * (0.3 + 0.7 * strong)), 2), beats


def _bars(beats, onset_low, chroma):
    """Every fourth beat, starting from the one with the most bass and chord changes."""
    if len(beats) < 8:
        return []
    f = np.clip(librosa.time_to_frames(beats, sr=SR, hop_length=HOP), 1, len(onset_low) - 2)
    low = np.maximum.reduce([onset_low[f - 1], onset_low[f], onset_low[f + 1]])
    blocks = librosa.util.sync(chroma, f, aggregate=np.median)[:, : len(f) + 1]
    change = np.linalg.norm(np.diff(blocks, axis=1), axis=0)[: len(f)]
    n = min(len(low), len(change))
    score = low[:n] / (low.mean() + 1e-9) + 2 * change[:n] / (change.mean() + 1e-9)
    phase = int(np.argmax([score[p::4].mean() for p in range(4)]))
    return [round(float(b), 3) for b in beats[phase::4]]


def _key(chroma: np.ndarray):
    heard = chroma.mean(axis=1)
    scores = sorted(((np.corrcoef(np.roll(profile, i), heard)[0, 1], i, mode)
                     for mode, profile in PROFILES.items() for i in range(12)), reverse=True)
    best, i, mode = scores[0]
    if not np.isfinite(best):
        return "C major", 0.0
    # Close runner-up means unsure. So does no note standing out: noise scores 0.01 here, music 0.15 or more
    stands_out = np.clip((heard.std() / (heard.mean() + 1e-9) - 0.03) / 0.1, 0, 1)
    confidence = np.clip(best, 0, 1) * np.clip((best - scores[1][0]) / 0.12, 0, 1) * stands_out
    return f"{NOTES[i]} {mode}", round(float(confidence), 2)


def _looping(mel: np.ndarray, bars: list[float]) -> float:
    """How much of the song is near-identical to four, eight or sixteen beats earlier."""
    if len(bars) < 12:
        return 0.0
    f = librosa.time_to_frames(bars, sr=SR, hop_length=HOP)
    size = int(np.median(np.diff(f)))
    rows = [mel[:, a:a + size] for a in f if a + size <= mel.shape[1]]
    rows = [((r - r.mean()) / (r.std() + 1e-9)).ravel() for r in rows]
    same = [max(np.dot(rows[i], rows[i - lag]) / rows[i].size for lag in (1, 2, 4) if i >= lag) for i in range(1, len(rows))]
    return round(float(np.mean(np.array(same) > 0.9)), 2)


def heard_vocals(vocal_db: list[float], step_s: float = 0.1, join: float = 1.0) -> tuple[list[tuple[float, float]], float]:
    """Where the separated singing is audible, and how clear-cut that was."""
    db = np.asarray(vocal_db)
    if not len(db):
        return [], 0.0
    level = max(np.percentile(db, 95) - 24, -48)  # -48: what leaks through when nobody is singing
    spans = []
    for i in np.flatnonzero(db > level):
        if spans and i - spans[-1][1] <= join / step_s:
            spans[-1][1] = i
        else:
            spans.append([i, i])
    spans = [(round(float(a * step_s), 2), round(float((b + 1) * step_s), 2)) for a, b in spans if (b - a + 1) * step_s >= 0.6]
    unclear = float(np.mean(np.abs(db - level) < 4))
    return spans, round(max(0.0, 1 - 2 * unclear), 2)


def snap_lines(lines: list[LyricLine], vocals: list[tuple[float, float]]) -> list[LyricLine]:
    """The raw timings stretch lines over intros and solos. Shrink each to where singing is heard."""
    out = []
    for line in lines:
        heard = [(max(a, line.start), min(b, line.end)) for a, b in vocals if min(b, line.end) - max(a, line.start) > 0.2]
        if heard:
            out.append(LyricLine(text=line.text, start=round(heard[0][0], 2), end=round(heard[-1][1], 2)))
    return out


def syllables(text: str) -> int:
    """A rough count."""
    return max(1, sum(max(1, len(re.findall(r"[aeiouy]+", w)) - (w.endswith("e") and len(w) > 3)) for w in re.findall(r"[a-z']+", text.lower())))


def lost_words(lines: list[LyricLine]) -> bool:
    """Whether the singer ran out of words: the last lines crammed into an instant, then half a minute of made-up singing.

    In 17 songs this was true for the one the listener complained about (6 crammed lines, one stretched by 49 seconds). The others had 3 and 20 at most."""
    if len(lines) < 6:
        return False
    took = [(x.end - x.start, syllables(x.text)) for x in lines]
    usual = float(np.median([t / n for t, n in took]))
    crammed = sum(n / max(0.05, t) > 9 for t, n in took)
    stretched = sum(max(0.0, t - 3.5 * usual * n) for t, n in took)
    return crammed > max(4, len(lines) * 0.17) or stretched > 32


def sung_lines(lines: list[LyricLine]) -> list[LyricLine]:
    """Drop section tags such as [Chorus], which are timed too but not sung."""
    return [x for x in lines if x.end > x.start and not re.fullmatch(r"\s*(\[.*\]?|.*\])?\s*", x.text)]


def analyse(audio: np.ndarray, expected_bpm: float | None = None, has_vocals: bool = True,
            lyrics: list[LyricLine] = (), vocal_db: list[float] | None = None,
            known_vocals: list[tuple[float, float]] | None = None) -> SongAnalysis:
    """`expected_bpm` only settles half-time or double-time, never the tempo itself."""
    if audio.ndim == 1:
        audio = np.stack([audio, audio], axis=1)
    start, end = sound_edges(audio)
    lufs = loudness(audio)
    peak = float(np.abs(audio).max()) or 1.0
    gain = min(10 ** ((TARGET_LUFS - lufs) / 20), PEAK_CEILING / peak)

    mono = librosa.resample(audio.mean(axis=1).astype(np.float32), orig_sr=RATE, target_sr=SR, res_type="soxr_mq")
    mono = mono[int(start * SR): int(end * SR)]
    if len(mono) < 4 * SR:
        bpm, bpm_conf, bars, key, key_conf, looping = expected_bpm or 120, 0.0, [], "C major", 0.0, 0.0
    else:
        mel = librosa.power_to_db(librosa.feature.melspectrogram(y=mono, sr=SR, hop_length=HOP, n_mels=64), ref=np.max)
        onset = librosa.onset.onset_strength(S=mel, sr=SR)
        chroma = librosa.feature.chroma_cqt(y=mono, sr=SR, hop_length=HOP)[:, : mel.shape[1]]
        bpm, bpm_conf, beats = _tempo(onset, expected_bpm)
        bars = _bars(beats, librosa.onset.onset_strength(S=mel[:8], sr=SR), chroma)
        key, key_conf = _key(chroma)
        looping = _looping(mel, bars)

    lines = sung_lines(list(lyrics))
    if known_vocals is not None:
        vocals, vocal_conf = known_vocals, 1.0
    elif not has_vocals:  # the detector mistakes lead guitar for singing, so don't ask it
        vocals, vocal_conf = [], 1.0
    elif vocal_db:
        vocals, vocal_conf = heard_vocals(vocal_db)
        lines = snap_lines(lines, vocals)
    else:  # a song we have not measured could be singing anywhere
        vocals, vocal_conf = [(start, end)], 0.0
    vocals = [(max(start, a), min(end, b)) for a, b in vocals if min(end, b) > max(start, a)]
    return SongAnalysis(seconds=round(len(audio) / RATE, 2), start=round(start, 3), end=round(end, 3), loudness_lufs=round(lufs, 1),
                        gain=round(gain, 3), bpm=round(bpm, 2), bpm_confidence=bpm_conf, bars=[round(b + start, 3) for b in bars],
                        key=key, key_confidence=key_conf, vocals=vocals, vocal_confidence=vocal_conf, lyrics=lines, looping=looping)
