import threading
import time

import numpy as np
import pytest

from app.hosts import HOSTS
from app.providers import chatterbox
from app.providers.voices import Voices, in_pieces, on_air, paced, plain


def test_captions_have_no_stage_directions():
    assert plain("Well. [sigh] It was the kettle [chuckle], again.") == "Well. It was the kettle, again."


def test_long_talks_are_spoken_a_few_sentences_at_a_time():
    text = "This is one sentence of a certain length. " * 12
    pieces = in_pieces(text)
    assert len(pieces) > 1 and all(len(p) < 230 and p.endswith(".") for p in pieces) and " ".join(pieces) == text.strip()


def test_every_voice_leaves_the_desk_equally_loud():
    rng = np.random.default_rng(0)
    levels = [np.sqrt((on_air(rng.normal(0, x, 48000), 24000) ** 2).mean()) for x in (0.01, 0.3)]
    assert levels[0] == pytest.approx(levels[1], rel=0.05) and 0.08 < levels[0] < 0.14


def test_a_rushed_reading_is_slowed_down_mostly_in_the_pauses():
    rate = 24000
    talk, pause = np.sin(np.arange(2 * rate) * 0.05) * 0.3, np.zeros(rate // 4)
    x = np.concatenate([talk, pause, talk, pause, talk]).astype(np.float32)
    slow = paced(x, rate, 9.0)
    assert 7.7 < len(slow) / rate < 8.6 and np.abs(np.diff(slow)).max() < 0.05  # and no clicks
    assert paced(x, rate, 6.0) is x


class Natural:
    def __init__(self, seconds=None):
        self.seconds, self.asked = seconds, []

    def available(self):
        return True

    def render(self, text, voice, urgent):
        self.asked.append((text, voice))
        return np.random.default_rng(0).normal(0, 0.1, int(24000 * (self.seconds or 0.35 * len(plain(text).split()))))


class Simple:
    def render(self, text, voice, speed):
        self.said = text, voice
        return np.random.default_rng(0).normal(0, 0.1, 24000), 24000


async def test_the_natural_voice_is_used_and_a_stumble_falls_back(tmp_path):
    good, simple = Natural(), Simple()
    s = await Voices(good, simple).speak("Hello there. [laugh] It is only me.", tmp_path, HOSTS["luna"])
    assert good.asked == [("Hello there. [laugh] It is only me.", "luna")] and s.path.exists() and s.text == "Hello there. It is only me."
    bad = Natural(seconds=30)
    await Voices(bad, simple).speak("Hello. [laugh]", tmp_path, HOSTS["luna"])
    assert len(bad.asked) == 2 and simple.said == ("Hello.", HOSTS["luna"].backup)


def test_a_reply_overtakes_a_talk_segment_being_prepared(monkeypatch):
    """With stand-ins for the model's parts: the prepared one must finish second though it started first."""
    class Part:
        def __init__(self, work):
            self.run = lambda _, x: work(x)

        def get_inputs(self):
            return []
    turns = []

    def think(x):
        turns.append(threading.current_thread().name)
        time.sleep(0.01)
        scores = np.zeros((1, 1, 7000))
        scores[0, 0, chatterbox.STOP if x["position_ids"][0, -1] > 40 else 5] = 1000
        return [scores]
    zeros = np.zeros((1, 1, 1024), np.float32)
    voice = {"cond_emb": zeros, "prompt_token": np.zeros((1, 1), np.int64), "speaker_embeddings": zeros, "speaker_features": zeros}
    v = chatterbox.Chatterbox()
    v._parts = {"embed": Part(lambda x: [zeros]), "think": Part(think), "sound": Part(lambda x: [np.zeros((1, 10))])}
    v._tokens = type("T", (), {"encode": lambda self, t: type("E", (), {"ids": [1]})})()
    text = "word " * 20
    jobs = [threading.Thread(target=v.render, args=(text, voice, 1, now), name=n) for n, now in (("later", False), ("now", True))]
    jobs[0].start()
    time.sleep(0.08)
    jobs[1].start()
    for j in jobs:
        j.join()
    assert turns[0] == turns[-1] == "later"
    first = turns.index("now")
    assert turns[first:].index("later") >= turns.count("now") - 1
