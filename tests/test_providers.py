import time

import numpy as np
import pytest
import soundfile as sf

from app import config
from app.audio import RATE, trim_end_silence
from app.lyrics import cliches, load, natural_length
from app.models import DjEvent, Lyrics, SongRequest, StationState
from app.providers.base import ProviderError
from app.providers.faulty import Faulty
from app.providers.mock_language import DJ_LINES, MockLanguage
from app.providers.mock_music import MockMusic, render


def band(audio, low, high):
    spectrum = np.abs(np.fft.rfft(audio.mean(axis=1))) ** 2
    f = np.fft.rfftfreq(len(audio), 1 / RATE)
    return spectrum[(f >= low) & (f < high)].sum() / spectrum.sum()


async def test_mock_song_is_a_real_file_of_the_right_length(tmp_path):
    song = await MockMusic().generate(SongRequest(state=StationState(), seconds=20), tmp_path)
    audio, rate = sf.read(song.path)
    assert rate == RATE and abs(len(audio) / rate - 20) < 0.05 and 0.5 < np.abs(audio).max() <= 1


def test_same_seed_same_song():
    r = SongRequest(state=StationState(), seconds=15, seed=4)
    assert np.array_equal(render(r)[0], render(r)[0])
    assert not np.array_equal(render(r)[0], render(r.model_copy(update={"seed": 5}))[0])


def test_drums_only_play_when_listed():
    drums = StationState(instruments=("drums", "piano"))
    none = StationState(instruments=("piano",))
    with_hits, without = (band(render(SongRequest(state=s, seconds=20))[0], 6000, 20000) for s in (drums, none))
    assert with_hits > 100 * without


def test_songs_end_in_silence_that_can_be_trimmed():
    audio, _ = render(SongRequest(state=StationState(), seconds=30))
    trimmed = trim_end_silence(audio)
    assert 1 * RATE < len(audio) - len(trimmed) < 10 * RATE
    assert len(trim_end_silence(np.zeros((RATE, 2)))) == 0


def test_vocals_leave_the_intro_and_outro_clear():
    state = StationState(station_type="vocal", bpm=100)
    audio, spans = render(SongRequest(state=state, seconds=60))
    end = len(trim_end_silence(audio)) / RATE
    assert spans and spans[0][0] >= 2 and spans[-1][1] <= end - 2
    assert len(spans) > 1  # there is a gap in the middle too
    assert render(SongRequest(state=StationState(station_type="instrumental"), seconds=60))[1] == []


@pytest.mark.parametrize("seconds", [1, 5, 45])
def test_short_songs_do_not_crash(seconds):
    assert len(render(SongRequest(state=StationState(station_type="vocal", bpm=50), seconds=seconds))[0]) == seconds * RATE


async def test_lyrics_have_tags_and_use_the_topic():
    lang = MockLanguage()
    plain = await lang.write_lyrics(StationState(), 90, 1)
    about = await lang.write_lyrics(StationState(topics=("parking tickets",)), 90, 1)
    for song in (plain, about):
        assert "[Verse" in song.text and "[Chorus]" in song.text and "{" not in song.title + song.text
    assert "parking tickets" in about.text and about.topic == "parking tickets"


async def test_lyrics_fit_short_songs():
    short, full = [(await MockLanguage().write_lyrics(StationState(), s, 3)).text for s in (75, 135)]
    assert "[Verse 2" not in short and short.count("[Chorus") == 2 and "[Verse 2" in full


async def test_lyrics_match_the_station():
    lang = MockLanguage()
    assert (await lang.write_lyrics(StationState(genre="chill rap"), 135, 1)).title in ("Slow Week", "Seen It")
    assert (await lang.write_lyrics(StationState(genre="r&b", station_type="unhinged"), 135, 1)).title == "Who Ate My Leftovers"


@pytest.mark.parametrize("event", DjEvent.__args__)
async def test_dj_always_has_something_to_say(event):
    details = [] if event == "unclear" else ["tempo: 78 → 90 BPM", "instruments: +saxophone"]
    for seed in range(len(DJ_LINES[event])):
        line = await MockLanguage().dj_line(event, StationState(), details, seed)
        assert line and "{" not in line and "→" not in line


async def test_speech_makes_audio(tmp_path):
    speech = await config.load_providers().speech.speak("You're listening to the radio.", tmp_path)
    assert speech.path.exists() and 1 < speech.seconds < 6


async def test_faults_can_be_simulated(tmp_path):
    with pytest.raises(ProviderError):
        await Faulty(MockMusic(), fail_rate=1).generate(SongRequest(state=StationState()), tmp_path)
    t = time.perf_counter()
    await Faulty(MockLanguage(), delay_s=0.2).interpret("faster", StationState())
    assert time.perf_counter() - t >= 0.15


def test_providers_come_from_settings(monkeypatch):
    monkeypatch.setenv("MUSIC_FAIL_RATE", "0.5")
    assert isinstance(config.load_providers().music, Faulty)
    monkeypatch.setenv("MUSIC_PROVIDER", "nope")
    with pytest.raises(ValueError, match="nope"):
        config.load_providers()


async def test_song_takes_its_title_from_the_lyrics(tmp_path):
    r = SongRequest(state=StationState(station_type="vocal"), seconds=5, lyrics=Lyrics(title="Hi", text="[Verse]"))
    assert (await MockMusic().generate(r, tmp_path)).title == "Hi"


async def test_dj_explains_contradictions_and_leads_with_bans():
    lang, state = MockLanguage(), StationState()
    assert await lang.dj_line("unclear", state, ["You asked for both."], 0) == "You asked for both."
    line = await lang.dj_line("change", state, ["tempo: 78 → 68 BPM", "instruments: −horns", "never play: horns"], 0)
    assert "No more horns and 68 beats a minute" in line and "less" not in line.lower()


def test_song_length_follows_the_words():
    songs = {s.title: natural_length(s.text) for s in load("comedy") + load("topic")}
    assert all(60 <= n <= 150 for n in songs.values())
    assert songs["Unexpected Item"] < 110 and natural_length("[Verse]\nHi") == 60


def test_saved_radio_songs_avoid_stock_phrases():
    assert cliches("Neon shadows whispering into the night") == ["into the night", "neon", "shadows", "whispering"]
    assert {s.title: cliches(s.text) for s in load("radio") if cliches(s.text)} == {}
