"""The first start: asking for the key, and finding out what is missing."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import get_ready  # noqa: E402
import start  # noqa: E402

from app import product  # noqa: E402
from app.config import load_env  # noqa: E402

EXAMPLE = ROOT / ".env.example"


def answers(monkeypatch, *given):
    left = list(given)
    monkeypatch.setattr("builtins.input", lambda _: left.pop(0))
    return left


def test_the_key_is_asked_for_once_and_can_be_read_back(tmp_path, monkeypatch):
    env, key = tmp_path / ".env", "AQ.pretend-key_0123456789"
    left = answers(monkeypatch, "not a key", f"  {key} ")
    get_ready.make_env(env, EXAMPLE)
    assert not left
    monkeypatch.setattr("os.environ", found := {})
    load_env(env)
    assert found == {"GEMINI_API_KEY": key}
    get_ready.make_env(env, EXAMPLE)  # would fail if it asked again


def test_the_key_can_be_skipped(tmp_path, monkeypatch):
    answers(monkeypatch, "")
    get_ready.make_env(tmp_path / ".env", EXAMPLE)
    assert (tmp_path / ".env").read_text(encoding="utf-8") == EXAMPLE.read_text(encoding="utf-8")


def test_an_existing_env_is_left_alone(tmp_path, monkeypatch):
    answers(monkeypatch)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=mine")
    get_ready.make_env(tmp_path / ".env", EXAMPLE)
    assert (tmp_path / ".env").read_text() == "GEMINI_API_KEY=mine"


def test_nothing_there_is_not_the_radio():
    assert not start.is_radio("http://127.0.0.1:9")


def test_missing_music_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setenv("ACESTEP_HOME", str(tmp_path))
    with pytest.raises(product.NoMusic, match="--mock"):
        product.start_music(1)
