"""When each line of a song is sung. We know the words, so this only has to find them: Whisper listens to the singer alone, and
what it hears is laid next to the lyrics. Lines it missed go in next to the ones it found."""

import re
from statistics import median

import librosa
import numpy as np

ENOUGH = 0.35       # of the words. With fewer, the times would be guesses, and the page shows the words without them
MOST_APART_S = 3.0  # between two words of one line
FAR_S = 6.0
WORD_S = 0.35        # to sing one
IN_A_ROW = 0.6      # words that follow each other in both are far more likely to be the right ones: choruses repeat


def _plain(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", ""))


def sung(lyrics: str) -> list[str]:
    return [x.strip() for x in lyrics.splitlines() if _plain(x) and not x.startswith("[")]


def align(ours: list[str], theirs: list[tuple[str, float, float]]) -> list[tuple[int, int]]:
    """The pairs, in order, that agree on the most words overall."""
    n, m = len(ours), len(theirs)
    best = np.zeros((n + 1, m + 1))            # the best score of everything up to here
    ended = np.full((n + 1, m + 1), -np.inf)   # the same, with these two words paired
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if ours[i - 1] == theirs[j - 1][0]:
                near = j > 1 and theirs[j - 1][1] - theirs[j - 2][2] < MOST_APART_S
                ended[i, j] = 1 + max(best[i - 1, j - 1], ended[i - 1, j - 1] + IN_A_ROW if near else -np.inf)
            best[i, j] = max(ended[i, j], best[i - 1, j], best[i, j - 1])
    pairs, i, j, joined = [], n, m, False
    while i and j:
        if joined or ended[i, j] == best[i, j]:
            pairs.append((i - 1, j - 1))
            joined = ended[i, j] - 1 > best[i - 1, j - 1]
            i, j = i - 1, j - 1
        elif best[i - 1, j] == best[i, j]:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def _together(times: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """One word heard far from the rest of its line was a mistake."""
    groups = [[times[0]]]
    for t in times[1:]:
        if t[0] - groups[-1][-1][1] > MOST_APART_S:
            groups.append([])
        groups[-1].append(t)
    return max(groups, key=len)


def match(lines: list[str], heard: list[tuple[str, float, float]], seconds: float = float("inf")) -> list[dict]:
    """`heard` is words with when they start and end."""
    ours = [(w, i) for i, line in enumerate(lines) for w in _plain(line)]
    theirs = [(w, a, b) for text, a, b in heard for w in _plain(text)]
    pairs = align([w for w, _ in ours], theirs)
    if not ours or len(pairs) < ENOUGH * len(ours):
        return []
    times: dict[int, list[tuple[float, float]]] = {}
    for a, b in pairs:
        times.setdefault(ours[a][1], []).append(theirs[b][1:])
    starts: dict[int, float] = {}
    ends: dict[int, float] = {}
    for i, t in sorted(times.items()):
        t = _together(t)
        starts[i], ends[i] = t[0][0], t[-1][1]
        unheard = [w for w, line in ours if line == i].index(next(ours[a][0] for a, b in pairs if ours[a][1] == i and theirs[b][1:] == t[0]))
        starts[i] = max(ends.get(i - 1, 0.0), starts[i] - WORD_S * unheard) if unheard else starts[i]  # its first words were missed
    known = sorted(starts)
    usual = median([starts[b] - starts[a] for a, b in zip(known, known[1:]) if b == a + 1] or [3.5])
    for a, b in zip([-1, *known], [*known, len(lines)]):
        missing = b - a - 1
        if not missing:
            continue
        after = ends[a] if a >= 0 else 0.0
        before = starts[b] if b < len(lines) else min(seconds, after + usual * missing)
        step = (before - after) / missing
        if a < 0 or b < len(lines) and before - after > usual * missing + FAR_S:  # the rest of the gap is a solo
            step = min(step, usual)
            after = before - step * missing
        for k in range(missing):
            starts[a + 1 + k], ends[a + 1 + k] = after + step * k, after + step * (k + 1)
    out, last = [], 0.0
    for i, line in enumerate(lines):
        start = min(max(last, starts[i]), max(0.0, seconds - 0.2))
        out.append({"text": line, "start": round(start, 2), "end": round(max(start + 0.2, ends[i]), 2)})
        last = start
    return out


def lines(voice: np.ndarray, rate: int, lyrics: str, model) -> list[dict]:
    """`voice` is the singer alone and `model` a loaded Whisper."""
    words = sung(lyrics)
    if not words:
        return []
    mono = librosa.resample(voice.mean(axis=1).astype(np.float32), orig_sr=rate, target_sr=16_000, res_type="soxr_mq")
    mono = mono / max(0.05, float(np.abs(mono).max())) * 0.9
    parts, _ = model.transcribe(mono, language="en", beam_size=1, word_timestamps=True, vad_filter=True, condition_on_previous_text=False,
                                temperature=0.0, initial_prompt=" ".join(words)[:400])
    return match(words, [(w.word, w.start, w.end) for p in parts for w in p.words or []], len(voice) / rate)
