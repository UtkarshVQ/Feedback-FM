import io
import json
from pathlib import Path

import httpx
import numpy as np
import pytest
import soundfile as sf

from app import timing, unmix
from app.models import Lyrics, SongRequest, StationState
from app.providers import engine
from app.providers.base import NotReady, ProviderError
from app.providers.engine import Engine

SONG = SongRequest(state=StationState(), seconds=90, seed=5, lyrics=Lyrics(title="Hi", text="[verse]\nhi there"))
QUIET = SongRequest(state=StationState(station_type="instrumental"))


def wav(seconds=2.0) -> bytes:
    out = io.BytesIO()
    sf.write(out, np.random.default_rng(1).normal(0, 0.1, (int(48000 * seconds), 2)), 48000, format="WAV")
    return out.getvalue()


def fake(states=("done",), seen=None, sound=None):
    """A stand-in for the engine. It sends the song the way the real one does: several parts, with raw numbers after the sound."""
    states, sound = list(states), wav() if sound is None else sound

    def answer(request):
        if seen is not None:
            seen.append(request)
        if request.url.path == "/synth":
            return httpx.Response(200, json={"id": "7"})
        assert request.url.params["id"] == "7"
        if "result" in request.url.params:
            body = b"--xx\r\nContent-Type: audio/wav\r\n\r\n" + sound + b"\r\n--xx\r\nContent-Type: application/octet-stream\r\n\r\n\x00\r\n\x01\r\n--xx--\r\n"
            return httpx.Response(200, content=body, headers={"content-type": "multipart/mixed; boundary=xx"})
        status = states.pop(0) if len(states) > 1 else states[0]
        if isinstance(status, Exception):
            raise status
        return httpx.Response(200, json={"status": status})
    return Engine("http://engine", transport=httpx.MockTransport(answer))


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(engine, "POLL_S", 0.01)
    monkeypatch.setattr(unmix, "available", lambda: False)


async def test_a_song_is_ordered_and_arrives_whole(tmp_path):
    seen = []
    song = await fake(["running", "done"], seen).generate(SONG, tmp_path)
    audio, rate = sf.read(song.path, always_2d=True)
    assert rate == 48000 and audio.shape == (96000, 2) and np.allclose(audio, sf.read(io.BytesIO(wav()))[0], atol=1e-3)
    order = json.loads(seen[0].content)
    assert "hi there" in order["lyrics"] and order["duration"] == 90 and order["seed"] == 5
    assert order["synth_model"] and order["inference_steps"] == 32 and order["output_format"] == "wav16"
    await fake(seen=seen).generate(QUIET, tmp_path)
    assert [json.loads(r.content) for r in seen if r.url.path == "/synth"][-1]["lyrics"] == "[Instrumental]"


async def test_settings_can_be_changed(monkeypatch):
    monkeypatch.setenv("ENGINE_INFERENCE_STEPS", "12")
    monkeypatch.setenv("ENGINE_SHIFT", "")
    order = fake().order(SONG)
    assert order["inference_steps"] == 12 and order["shift"] == 1.0
    monkeypatch.setenv("ENGINE_SPEED", "Quick")
    assert fake().order(SONG)["shift"] == 3.0


async def test_a_slow_computer_changes_to_the_quick_model(monkeypatch):
    e = fake()
    for took in (80, 20, 80):  # the first song loads everything, and one slow song may be bad luck
        e.took = {"music": took}
        e._keep_up(90)
    assert e.order(SONG)["synth_model"] == engine.CAREFUL["synth_model"]
    e._keep_up(90)
    assert e.order(SONG)["synth_model"] == engine.QUICK["synth_model"]
    monkeypatch.setenv("ENGINE_SPEED", "careful")
    e = fake()
    e.took = {"music": 500}
    e._keep_up(90), e._keep_up(90)
    assert e.speed == "careful"


async def test_one_bad_answer_does_not_lose_a_song(tmp_path):
    assert (await fake([httpx.ReadError("hung up"), httpx.ReadError("hung up"), "done"]).generate(SONG, tmp_path)).path.exists()


async def test_failures(tmp_path, monkeypatch):
    with pytest.raises(ProviderError, match="failed the song"):
        await fake(["failed"]).generate(SONG, tmp_path)
    with pytest.raises(ProviderError, match="no sound"):
        await fake(sound=b"nonsense").generate(SONG, tmp_path)
    monkeypatch.setattr(engine, "time_limit", lambda s: 0.05)
    seen = []
    with pytest.raises(ProviderError, match="no song after"):
        await fake(["running"], seen).generate(SONG, tmp_path)
    assert seen[-1].method == "POST" and seen[-1].url.params["cancel"] == "1"  # or it would go on using the graphics card

    def refuse(request):
        raise httpx.ConnectError("refused")
    with pytest.raises(NotReady):
        await Engine("http://engine", transport=httpx.MockTransport(refuse)).generate(SONG, tmp_path)
    assert not list(tmp_path.iterdir())


async def test_the_singer_is_measured_and_trouble_there_never_loses_the_song(tmp_path, monkeypatch):
    monkeypatch.setattr(unmix, "available", lambda: True)
    monkeypatch.setattr(unmix, "singer", lambda audio, rate: audio * 0.5)
    song = await fake().generate(SONG, tmp_path)
    assert song.band.exists() and len(song.vocal_db) == 20

    def broken(audio, rate):
        raise RuntimeError("no memory")
    monkeypatch.setattr(unmix, "singer", broken)
    song = await fake().generate(SONG, tmp_path)
    assert song.path.exists() and song.band is None


def test_finding_the_singer_keeps_time_and_length(monkeypatch):
    class Everything:  # a model that calls all of it singing
        def get_inputs(self):
            return [type("I", (), {"name": "x"})]

        def run(self, _, given):
            return [given["x"]]
    monkeypatch.setattr(unmix, "_load", lambda: Everything())
    t = np.arange(48000 * 7) / 48000
    x = np.stack([np.sin(2 * np.pi * 440 * t), np.sin(2 * np.pi * 660 * t)], axis=1).astype(np.float32) * 0.3
    got = unmix.singer(x, 48000) / unmix.LOUDER
    assert got.shape == x.shape and np.abs(got - x)[4800:-4800].max() < 0.01


def said(text, start, step=0.4):
    return [(w, start + i * step, start + i * step + 0.3) for i, w in enumerate(text.split())]


def test_a_chorus_is_matched_to_the_right_time():
    lines = ["Rain on the window", "We ride at dawn", "We ride at dawn", "Coffee gone cold", "We ride at dawn"]
    heard = said("rain on the window", 10) + said("we ride at dawn", 14) + said("we write at dawn", 18) + said("coffee gone cold", 60) + said("we ride at dawn", 64)
    assert [round(x["start"]) for x in timing.match(lines, heard)] == [10, 14, 18, 60, 64]


def test_lines_that_were_missed_go_next_to_the_others():
    lines = ["one two three", "four five six", "seven eight nine", "ten eleven twelve"]
    got = timing.match(lines, said("one two three", 10) + said("four five six", 14) + said("ten eleven twelve", 60))
    assert got[2]["start"] > 50  # not in the middle of the solo
    got = timing.match(lines, said("one two three", 10) + said("four five six", 14) + said("seven eight nine", 18), seconds=21)
    assert 18 < got[3]["start"] < 21
    late = timing.match(["alpha beta gamma delta", "four five six"], said("gamma delta", 10.8) + said("four five six", 14))
    assert late[0]["start"] == pytest.approx(10.1)
    assert timing.match(lines, said("something else entirely", 5)) == []
    assert timing.sung("[verse]\nhi\n\n(oh)") == ["hi", "(oh)"]


def test_the_model_it_asks_for_is_one_that_gets_downloaded():
    from app.downloads import pinned
    got = {Path(f["path"]).name for f in pinned() if f["path"].startswith("models/music/")}
    assert {engine.CAREFUL["synth_model"], engine.QUICK["synth_model"]} <= got  # the engine wants the whole file name, or it refuses every song


def test_nvidias_library_is_unpacked_next_to_the_engine(tmp_path, monkeypatch):
    import zipfile

    from app.downloads import Downloads, fingerprint, pinned
    file = next(f for f in pinned() if "cublas" in f["path"])
    made = tmp_path / "made.zip"
    with zipfile.ZipFile(made, "w") as z:
        for name in file["unpack"]:
            z.writestr(name, name)
    asked = []
    monkeypatch.setattr(Downloads, "_stream", lambda self, f, part: (asked.append(f["url"]), part.write_bytes(made.read_bytes())))
    file = {**file, "size": made.stat().st_size, "sha256": fingerprint(made)}
    Downloads([file], tmp_path).run()
    Downloads([file], tmp_path).run()  # already there
    assert asked == [file["url"]] and {f.name: f.read_text() for f in (tmp_path / "engine").iterdir()} == {Path(n).name: n for n in file["unpack"]}
