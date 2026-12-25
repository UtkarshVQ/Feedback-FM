"""A small synthesizer standing in for ACE-Step, so the radio runs without a GPU.

It follows the station's tempo, key, instruments and exclusions, and copies two
ACE-Step habits the radio must cope with: silence at the end of every song, and
vocals that only happen in some sections. "Vocals" are a wordless sung melody.
"""

import asyncio
import uuid
from pathlib import Path

import numpy as np

from ..audio import RATE, normalise_peak, write
from ..genres import family
from ..models import GeneratedSong, SongRequest

SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}
PROGRESSIONS = {"major": [[0, 5, 3, 4], [0, 3, 4, 3], [0, 4, 5, 3]], "minor": [[0, 5, 2, 6], [0, 3, 6, 4], [0, 6, 5, 6]]}
HITS = {"drums", "percussion", "timpani"}
BASSES = {"bass", "upright bass", "synth bass", "tuba"}
PADS = {"synth pads", "strings", "organ", "accordion", "brass"}


def _t(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def _tone(freq, seconds, harmonics, decay=0.0, attack=0.01):
    t = _t(seconds)
    wave = sum(a * np.sin(2 * np.pi * freq * n * t) for n, a in enumerate(harmonics, 1) if freq * n < RATE / 2.2)
    env = np.minimum(1, t / attack) * np.minimum(1, (seconds - t) / 0.03) * np.exp(-decay * t)
    return wave * env


def _voice(freq, seconds):
    """A sung 'ah': vibrato, with harmonics shaped around vowel resonances."""
    t = _t(seconds)
    phase = 2 * np.pi * freq * t + 0.25 * np.sin(2 * np.pi * 5.5 * t) * freq / 100
    wave = np.zeros_like(t)
    for n in range(1, 16):
        f = freq * n
        gain = np.exp(-(((f - 750) / 250) ** 2)) + 0.7 * np.exp(-(((f - 1200) / 300) ** 2)) + 0.15 / n
        wave += gain * np.sin(n * phase)
    return wave * np.minimum(1, t / 0.05) * np.minimum(1, (seconds - t) / 0.08)


def _kick():
    t = _t(0.25)
    return np.sin(2 * np.pi * (50 * t + 12 * (1 - np.exp(-t * 30)))) * np.exp(-t * 14)


def _noise(rng, seconds, decay):
    return np.diff(rng.standard_normal(int(seconds * RATE) + 1)) * 0.5 * np.exp(-_t(seconds) * decay)


def render(request: SongRequest, sing: bool = True) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """Return stereo audio exactly request.seconds long, and where the vocals are (left silent if not `sing`)."""
    state, rng = request.state, np.random.default_rng(request.seed)
    banned = {b for x in state.exclusions for b in family(x)}
    playing = {i for i in state.instruments if i not in banned}
    tonic, mode = state.key.split()
    root = SEMITONES[tonic[0]] + {"#": 1, "b": -1}.get(tonic[1:], 0)
    scale = SCALES[mode]
    progression = PROGRESSIONS[mode][rng.integers(len(PROGRESSIONS[mode]))]

    def freq(degree, octave):
        return 440 * 2 ** ((root + scale[degree % 7] + 12 * (octave + degree // 7) - 57) / 12)

    beat = 60 / state.bpm
    bar = 4 * beat
    silence = min(rng.uniform(1.5, 5), request.seconds * 0.15)
    bars = max(2, int((request.seconds - silence) / bar))
    edge = 1 if bars < 8 else 2  # bars of intro and outro
    left, right = np.zeros((2, int(request.seconds * RATE)))

    def add(sound, at, gain, pan=0.0):
        i = int(at * RATE)
        sound = sound[: max(0, len(left) - i)] * gain
        left[i:i + len(sound)] += sound * (1 - max(0, pan))
        right[i:i + len(sound)] += sound * (1 + min(0, pan))

    kick, snare, hat = _kick(), _noise(rng, 0.18, 22), _noise(rng, 0.05, 80)
    motif = rng.integers(0, 5, 8)
    sings = state.has_vocals and "vocals" not in banned
    pitched = playing - HITS - BASSES
    spans = []
    for b in range(bars):
        t0, chord = b * bar, progression[b % 4]
        middle = edge <= b < bars - edge
        for n, step in enumerate((0, 2, 4)):
            pan = (n - 1) * 0.3
            if playing & PADS:
                add(_tone(freq(chord + step, 4), bar, [1, 0.4, 0.2], attack=0.3), t0, 0.12, pan)
            if pitched - PADS or not pitched:
                for hit in (0, 1.5, 3) if state.bpm > 90 else (0, 2):
                    add(_tone(freq(chord + step, 4), 1.5 * beat, [1, 0.5, 0.25, 0.1], decay=3), t0 + hit * beat, 0.16, pan)
        if playing & BASSES and (middle or b >= edge):
            for hit in (0, 1.5, 2, 3.5):
                add(_tone(freq(chord, 2), 0.45 * beat, [1, 0.6, 0.3], decay=2), t0 + hit * beat, 0.35)
        if playing & HITS and b >= edge:
            for q in range(4):
                add(kick if q % 2 == 0 else snare, t0 + q * beat, 0.7 if q % 2 == 0 else 0.35)
                add(hat, t0 + q * beat, 0.15, 0.3)
                add(hat, t0 + (q + 0.5) * beat, 0.12, 0.3)
        phrase = (b - edge) % 8
        if sings and middle and phrase < 6:  # sing six bars, rest for two
            for q in range(4):
                if sing:
                    add(_voice(freq(chord + int(motif[(b * 4 + q) % 8]), 4), beat * 0.95), t0 + q * beat, 0.16)
            if spans and abs(spans[-1][1] - t0) < 1e-6:
                spans[-1] = (spans[-1][0], t0 + bar)
            else:
                spans.append((t0, t0 + bar))
        elif middle and b % 2:
            for q in range(2):
                add(_tone(freq(chord + int(motif[(b + q) % 8]), 5), beat, [1, 0.2], decay=2.5), t0 + 2 * q * beat, 0.1, -0.4)
    audio = np.stack([left, right], axis=1)
    end = int(min(bars * bar, request.seconds) * RATE)
    audio[end:] = 0
    n = min(end, int(1.0 * RATE))
    audio[end - n:end] *= np.linspace(1, 0, n)[:, None]
    return normalise_peak(audio), [(round(a, 3), round(z, 3)) for a, z in spans]


class MockMusic:
    name = "mock"

    async def generate(self, request: SongRequest, folder: Path) -> GeneratedSong:
        audio, spans = await asyncio.to_thread(render, request)
        path = folder / f"{uuid.uuid4().hex}.flac"
        seconds = await asyncio.to_thread(write, path, audio)
        band = None
        if spans:
            band = path.with_suffix(".band.flac")
            await asyncio.to_thread(lambda: write(band, render(request, sing=False)[0]))
        return GeneratedSong(path=path, band=band, seconds=seconds, provider=self.name, true_vocal_spans=spans,
                             title=request.lyrics.title if request.lyrics else None)
