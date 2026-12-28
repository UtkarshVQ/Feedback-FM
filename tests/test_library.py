import numpy as np
import soundfile as sf

from app.library import Library
from app.models import StationState

lib = Library()


def test_saved_files_play_and_match_the_manifest():
    for t in lib.fallbacks:
        audio, rate = sf.read(t.path)
        assert abs(len(audio) / rate - t.seconds) < 0.2, t.file
        tail = audio[-int(1.0 * rate):]
        assert np.sqrt((tail**2).mean()) > 1e-4, f"{t.file} ends in dead air"
    assert set(lib.analysis) == {t.file for t in lib.fallbacks}


def test_saved_songs_have_a_band_version_of_the_same_length():
    for t in lib.fallbacks:
        assert t.band
        if t.band:
            assert abs(sf.info(t.band).duration - t.seconds) < 0.2, t.file


def test_the_listeners_own_songs_are_kept_and_found_again(tmp_path):
    ours = Library(kept_folder=tmp_path / "saved")
    source, about = lib.fallbacks[-1], dict(title="My Song", genre="pop", bpm=100, key="C major", instruments=["synth"], vocals=True)
    first = ours.keep(source.path, source.band, lib.analysis[source.file], **about)
    second = ours.keep(source.path, None, lib.analysis[source.file], **about)
    assert first.title == "My Song" and second.title == "My Song (2)"
    again = Library(kept_folder=tmp_path / "saved")
    assert {t.title for t in again.kept} == {"My Song", "My Song (2)"} and all(t.path.exists() for t in again.kept)
    assert again.forget("My Song") and not first.path.exists() and second.path.exists() and not again.forget("My Song")


def test_picks_the_closest_track():
    assert lib.pick_fallback(StationState(genre="funk", bpm=108)).genre == "funk"


def test_a_mix_is_bridged_by_a_song_of_its_own_kind():
    s = StationState(genre="metal", bpm=138, blend=(("metal", 0.6), ("pop punk", 0.4)))
    first = lib.pick_fallback(s)
    assert first.genre == "metal"
    assert lib.pick_fallback(s, [first.file]).genre == "rock"


def test_a_saved_song_can_get_another_name(tmp_path):
    ours, source = Library(kept_folder=tmp_path / "saved"), lib.fallbacks[-1]
    for title in ("One", "Two"):
        ours.keep(source.path, None, lib.analysis[source.file], title=title, genre="pop", bpm=100, key="C major", instruments=["synth"], vocals=True)
    assert ours.rename("One", "Mine") == "Mine" and ours.rename("Mine", "Two") is None and ours.rename("nope", "x") is None
    again = Library(kept_folder=tmp_path / "saved")
    assert {t.title for t in again.kept} == {"Mine", "Two"} and all(t.path.exists() for t in again.kept)


def test_instrumental_stations_get_instrumental_tracks():
    assert not lib.pick_fallback(StationState(genre="r&b", bpm=84, station_type="instrumental")).vocals
    assert lib.pick_fallback(StationState(genre="r&b", bpm=84, station_type="unhinged")).vocals


def test_respects_bans_when_it_can():
    assert "horns" not in lib.pick_fallback(StationState(genre="funk", exclusions=("horns",))).instruments


def test_avoids_repeats_but_never_runs_out():
    s, recent = StationState(), []
    for _ in lib.fallbacks:
        recent.append(lib.pick_fallback(s, recent).file)
    assert len(set(recent)) == len(lib.fallbacks)
    assert lib.pick_fallback(s, recent)


def test_comedy_stays_on_comedy_stations():
    assert not any(lib.pick_fallback(StationState(genre=g)).comedy for g in ("r&b", "soul", "pop"))
    assert lib.pick_fallback(StationState(genre="r&b", bpm=84, station_type="unhinged")).comedy
