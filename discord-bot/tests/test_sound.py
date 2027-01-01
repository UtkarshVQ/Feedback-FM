import io

import numpy as np
import pytest
import soundfile as sf

from bot.sound import DUCKED, FRAME, LIVE_RATE, RATE, Doubler, Line, Mixer, decode, resample


def tone(seconds, level=.3, rate=RATE, hz=440):
    return level * np.sin(np.arange(round(seconds * rate)) * 2 * np.pi * hz / rate)


def song(seconds, level=.3):
    return (np.repeat(tone(seconds, level)[:, None], 2, 1) * 32767).astype(np.int16)


def play(mixer, seconds):
    return np.frombuffer(b"".join(mixer.render() for _ in range(round(seconds * 50))), "<i2").reshape(-1, 2) / 32767


def loud(x):
    return float(np.sqrt((x ** 2).mean()))


@pytest.fixture
def mixer():
    return Mixer(1.)


def test_twenty_milliseconds_the_way_discord_wants_them(mixer):
    assert len(mixer.render()) == 3840 and not any(mixer.render())


def test_a_song_starts_on_time_and_in_the_right_place(mixer):
    x = song(10)
    mixer.start("a", x, 1, mixer.at(1), 2, .001)
    out = play(mixer, 3)
    assert not out[:RATE].any() and loud(out[RATE:2 * RATE]) > .15
    assert np.allclose(out[RATE + 4800:RATE + 9600] * 32767, x[2 * RATE + 4800:2 * RATE + 9600] * .9, atol=3)
    assert mixer.heard("a") == pytest.approx(4)


def test_who_comes_late_joins_part_way(mixer):
    play(mixer, 5)
    mixer.start("a", song(10), 1, mixer.pos - 3 * RATE, 0, 4)
    assert mixer.heard("a") == pytest.approx(3)
    assert not mixer.start("b", song(2), 1, mixer.pos - 3 * RATE, 0, 4)  # over already
    assert "b" not in mixer.voices


def test_a_crossfade_has_no_hole_and_no_bump(mixer):
    mixer.start("a", song(10), 1, 0, 0, .01)
    mixer.start("b", song(10), 1, 4 * RATE, 0, 4)
    mixer.end("a", 4 * RATE, 4)
    out = play(mixer, 11)
    assert all(loud(out[i:i + RATE // 5]) > .15 for i in range(RATE, 10 * RATE, RATE // 5)) and np.abs(out).max() <= .9
    assert list(mixer.voices) == ["b"]


def test_interrupting_a_fade_carries_on_from_there(mixer):
    mixer.start("a", song(20), 1, 0, 0, .01)
    mixer.end("a", RATE, 4)
    play(mixer, 3)
    before = mixer.voices["a"].level(np.array([mixer.pos]))[0]
    mixer.end("a", mixer.pos, .5)
    assert mixer.voices["a"].level(np.array([mixer.pos]))[0] == pytest.approx(before, abs=1e-3)
    play(mixer, .6)
    assert not mixer.voices


def test_the_same_song_can_start_again_while_it_fades(mixer):
    mixer.start("a", song(20), 1, 0, 0, .01)
    play(mixer, 1)
    mixer.leave(["a"], mixer.pos, 1)
    mixer.start("a", song(20), 1, mixer.pos, 10, 1)
    assert mixer.heard("a") == pytest.approx(10) and loud(play(mixer, .9)[4800:]) > .1
    play(mixer, .2)
    assert not mixer._leaving


def test_a_pause_stops_the_music_but_not_the_rj(mixer):
    mixer.start("a", song(20), 1, 0, 0, .01)
    play(mixer, 2)
    mixer.paused = True
    play(mixer, 1)
    at = mixer.heard("a")
    assert not play(mixer, 1).any() and mixer.heard("a") == at < 2.6
    assert len(mixer.render()) == 3840  # a shorter frame makes the encoder read past its end
    line = Line("x", done=True)
    line.add(tone(1).astype(np.float32))
    mixer.say(line)
    assert len(mixer.render()) == 3840 and loud(play(mixer, .88)) > .1
    mixer.paused = False
    assert loud(play(mixer, 3)[RATE:]) > .15 and mixer.heard("a") == pytest.approx(at + 3, abs=.03)


def test_the_music_steps_back_for_the_rj(mixer):
    mixer.start("a", song(30), 1, 0, 0, .01)
    normal = loud(play(mixer, 2)[RATE:])
    line = Line("x", done=True)
    line.add(np.zeros(3 * RATE, np.float32))
    mixer.say(line)
    assert loud(play(mixer, 2.5)[RATE:]) == pytest.approx(normal * DUCKED, rel=.05)
    assert loud(play(mixer, 3)[2 * RATE + RATE // 2:]) == pytest.approx(normal, rel=.05)


def test_a_live_voice_in_uneven_pieces_is_whole(mixer):
    whole, doubler, line = tone(2, rate=LIVE_RATE), Doubler(), Line("x")
    mixer.say(line)
    out = []
    for i in range(0, len(whole), 1200):
        line.add(doubler(whole[i:i + 1200]))
        out.append(play(mixer, .04))
    line.done = True
    out = np.concatenate([*out, play(mixer, 1)])[:, 0]
    heard = out[np.argmax(np.abs(out) > .01):][:round(1.9 * RATE)]
    assert loud(heard) == pytest.approx(.3 * .9 / 2 ** .5, rel=.03) and np.abs(np.diff(heard)).max() < .02  # a seam would click
    assert mixer._speaking is None


def test_a_line_that_never_comes_doesnt_block_the_next(mixer):
    after = Line("b", done=True)
    after.add(tone(1).astype(np.float32))
    mixer.say(Line("a"))
    mixer.say(after)
    assert not play(mixer, 14).any() and loud(play(mixer, 2)) > .05


def test_hush(mixer):
    line = Line("x", done=True)
    line.add(tone(5).astype(np.float32))
    mixer.say(line)
    play(mixer, 1)
    mixer.hush()
    assert not play(mixer, .5)[FRAME:].any()


def test_too_loud_is_turned_down_and_not_cut_off(mixer):
    for name in "abc":
        mixer.start(name, song(3, .6), 1.5, 0, 0, .01)
    out = play(mixer, 2)
    assert .8 < np.abs(out[RATE:]).max() <= .9


@pytest.mark.parametrize("rate,channels", [(48000, 2), (24000, 1), (44100, 2)])
def test_sound_files_of_every_kind(rate, channels):
    f = io.BytesIO()
    sf.write(f, np.repeat(tone(2, rate=rate)[:, None], channels, 1), rate, format="MP3", subtype="MPEG_LAYER_III")
    x = decode(f.getvalue())
    assert x.dtype == np.int16 and x.shape[1] == 2 and len(x) == pytest.approx(2 * RATE, abs=3000)
    middle = x[RATE // 2:RATE, 0] / 32767
    assert loud(middle) == pytest.approx(.3 / 2 ** .5, rel=.05) and np.argmax(np.abs(np.fft.rfft(middle))) == pytest.approx(220, abs=1)


def test_a_song_is_never_endless_and_rubbish_is_refused():
    f = io.BytesIO()
    sf.write(f, np.zeros(RATE * 10), RATE, format="WAV")
    assert len(decode(f.getvalue(), 3)) == 3 * RATE
    with pytest.raises((RuntimeError, ValueError)):
        decode(b"<html>not a song</html>")
    assert len(resample(np.zeros(0), 24000)) == 0


def test_the_encryption_is_one_discord_py_can_work_with():
    """Since davey 0.2 the keys have to be put in place by hand. A discord.py that doesn't do that is silent for everybody, without an error."""
    import inspect

    import davey
    from discord import gateway, voice_state
    by_hand = hasattr(davey.DaveSession, "prepare_transition")
    assert not by_hand or "prepare_transition" in inspect.getsource(gateway) + inspect.getsource(voice_state)
