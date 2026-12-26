"""The demo is put together from the real player, so changes to the page must not break it."""

import json
import re

import pytest

from scripts.build_demo import build


def test_the_demo_is_complete(tmp_path):
    tape, out = tmp_path / "tape", tmp_path / "out"
    (tape / "audio").mkdir(parents=True)
    (tape / "audio" / "song0.mp3").write_bytes(b"mp3")
    (tape / "recording.json").write_text(json.dumps({"songs": [{"title": "Café"}]}), encoding="utf-8")
    build(out, tape)
    build(out, tape)  # again, over the last one
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "tapenote" in page and "demo.js" in page
    for file in re.findall(r'(?:src|href)="([\w./-]+\.(?:js|css))"', page):
        assert (out / file).exists(), file
    for script in out.glob("*.js"):
        for needed in re.findall(r'(?:from|import)\s*\(?"\./([\w-]+\.js)"', script.read_text(encoding="utf-8")):
            assert (out / needed).exists(), f"{script.name} needs {needed}"
    assert (out / "audio" / "song0.mp3").exists() and (out / "fonts" / "anybody.woff2").exists()


def test_it_never_overwrites_a_folder_that_is_not_a_demo(tmp_path):
    (tmp_path / "mine.txt").write_text("keep me")
    tape = tmp_path.parent / f"{tmp_path.name}_tape"
    tape.mkdir()
    (tape / "recording.json").write_text("{}")
    with pytest.raises(SystemExit):
        build(tmp_path, tape)
    assert (tmp_path / "mine.txt").exists()
