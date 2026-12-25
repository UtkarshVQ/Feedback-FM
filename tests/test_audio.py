import numpy as np
from scipy.signal import welch

from app.audio import RATE, soften
from app.models import SongRequest, StationState
from app.providers.mock_music import render


def level(audio, low, high):
    f, p = welch(audio.mean(axis=1), RATE, nperseg=8192)
    return 10 * np.log10(p[(f >= low) & (f < high)].sum())


def test_soften_removes_the_whistle_and_tames_hits_but_leaves_the_body():
    song = render(SongRequest(state=StationState(bpm=174), seconds=20))[0]
    t = np.arange(len(song)) / RATE
    noisy = song + 0.01 * np.sin(2 * np.pi * 15_250 * t)[:, None]
    soft = soften(noisy, 1.0)
    assert soft.shape == noisy.shape
    assert level(soft, 15_200, 15_300) < level(noisy, 15_200, 15_300) - 10
    assert level(soft, 4000, 13_000) < level(noisy, 4000, 13_000) - 3
    assert abs(level(soft, 50, 3000) - level(noisy, 50, 3000)) < 0.2
