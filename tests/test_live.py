"""The live voice, against a pretend connection that follows the real one's order of events."""

import base64
import json
import random

import numpy as np
import pytest
import websockets
from websockets.frames import Close

from app.hosts import ACCENTS, HOSTS, TONES, with_voice
from app.models import Context, StationState
from app.providers.base import ProviderError, RateLimited
from app.providers.live import Live, accent, tidy

SOUND = base64.b64encode((np.sin(np.arange(24000) / 20) * 5000).astype("<i2").tobytes()).decode()
CONTEXT = Context(playing="Slow Week", talk=["Listener: hi"])


def speech(text):
    return [{"serverContent": {"modelTurn": {"parts": [{"inlineData": {"data": SOUND}}]}}}, {"serverContent": {"outputTranscription": {"text": text}}},
            {"serverContent": {"generationComplete": True}}, {"serverContent": {"turnComplete": True}}]


CALL = [{"toolCall": {"functionCalls": [{"id": "1", "name": "radio", "args": {"bpm": 80}}]}}, {"serverContent": {"generationComplete": True}}]


class Wire:
    def __init__(self, replies, sent):
        self.replies, self.sent = [{"setupComplete": {}}, *replies], sent

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def recv(self):
        x = self.replies.pop(0)
        if isinstance(x, Exception):
            raise x
        return json.dumps(x)

    async def close(self):
        pass


def live(*conversations):
    sent, waiting = [], list(conversations)

    async def connect(url, additional_headers=None, **kw):
        assert "secret" not in url and additional_headers == {"x-goog-api-key": "secret"}
        x = waiting.pop(0)
        if isinstance(x, Exception):
            raise x
        return Wire(x, sent)
    return Live("secret", connect), sent


OUT_OF_QUOTA = websockets.ConnectionClosedError(Close(1011, "You exceeded your current quota"), None)


async def test_the_spoken_answer_after_a_change_is_not_cut_off():
    x, sent = live([*CALL, *speech("Slower, then.")])
    talk = await x.answering(HOSTS["luna"], [HOSTS["rakim"]], StationState(), CONTEXT)
    setup = sent[0]["setup"]
    assert setup["generationConfig"]["speechConfig"] == {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "en-au-training-7"}}, "languageCode": "en-AU"}
    assert [f["name"] for f in setup["tools"][0]["functionDeclarations"]] == ["radio", "hand_over"]
    await talk.send(b"\0" * 50_000)
    assert [next(iter(m["realtimeInput"])) for m in sent[1:]] == ["activityStart", "audio", "audio", "activityEnd"]
    asked = []
    events = [e async for e in talk.events(lambda name, wishes: asked.append((name, wishes)) or "in a minute")]
    assert asked == [("radio", {"bpm": 80})] and [k for k, _ in events] == ["sound", "words"]
    assert sent[-1]["toolResponse"]["functionResponses"][0]["response"] == {"result": "in a minute"}


async def test_two_hosts_answer_each_other():
    x, sent = live([*speech("I bought a boat."), *speech("A small one."), *speech("Here is Slow Week.")], [*speech("A boat?"), *speech("[sigh] Right.")])
    clips = await x.perform("break", list(HOSTS.values()), StationState(), ["next: Slow Week"], random.Random(1), CONTEXT)
    assert [c.text for c in clips] == ["I bought a boat.", "A boat?", "A small one.", "Right.", "Here is Slow Week."]
    assert clips[0].host != clips[1].host and 0.1 < np.sqrt((clips[0].sound ** 2).mean()) < 0.13
    cues = [m["clientContent"]["turns"][0]["parts"][0]["text"] for m in sent if "clientContent" in m]
    assert "I bought a boat." in cues[1] and "next: Slow Week" in cues[-1]


async def test_limits_and_failures_use_the_spare_and_then_rest():
    x, _ = live([OUT_OF_QUOTA], speech("Hello."), OSError("no network"))
    talk = await x.aside(HOSTS["rakim"], [], StationState(), CONTEXT)
    with pytest.raises(RateLimited):
        [e async for e in talk.events()]
    assert x.ready  # the spare
    assert (await x.perform("welcome", [HOSTS["rakim"]], StationState(), [], random.Random(1), CONTEXT))[0].text == "Hello."
    with pytest.raises(ProviderError) as e:
        await x.aside(HOSTS["rakim"], [], StationState(), CONTEXT)
    assert not x.ready and "secret" not in str(e.value)


async def test_nothing_unsuitable_is_aired():
    x, _ = live(speech("What a damn day."))
    with pytest.raises(ProviderError):
        await x.perform("welcome", [HOSTS["rakim"]], StationState(clean_mode=True), [], random.Random(1), CONTEXT)


def test_voices():
    assert all(set(t.voices) == set(ACCENTS) for tones in TONES.values() for t in tones.values())
    assert HOSTS["rakim"].live == "en-ca-techagent-4" and with_voice(HOSTS["luna"], accent="irish").live == "en-ie-training-3"
    assert with_voice(HOSTS["luna"], "nope", "nope") == HOSTS["luna"]
    assert accent("en-ie-podcaster-2") == "en-IE" and accent("kore") == "en-US"
    assert tidy(" Well , *sigh* fine . [laugh]") == "Well, fine."
