import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Providers
from app.main import create_app, file_name
from app.models import Lyrics, SongRequest, StationState
from app.providers.acestep import AceStep
from app.providers.base import NotReady, ProviderError
from app.providers.faulty import Faulty
from app.providers.mock_language import MockLanguage
from app.providers.mock_music import MockMusic
from app.providers.mock_speech import MockSpeech
from app.station import Station


@pytest.fixture
def client(tmp_path):
    slow = Faulty(MockMusic(), delay_s=60)
    class FakeEars:
        async def hear(self, sound):
            return "switch to jazz" if len(sound) > 1000 else ""
    with TestClient(create_app(Station(Providers(slow, MockLanguage(), MockSpeech()), folder=tmp_path), FakeEars())) as c:
        yield c


def test_page_state_audio_and_messages(client):
    assert 'id="play"' in client.get("/").text
    assert all(client.get(p).headers["cache-control"] == "no-cache" for p in ("/", "/app.js", "/style.css"))  # an update shows up at once
    now = client.get("/api/state").json()["now"]["track"]
    assert client.get(now["url"]).content[:3] in (b"ID3", b"\xff\xfb\x94") or client.get(now["url"]).status_code == 200
    reply = client.post("/api/say", json={"text": "switch to metal"}).json()
    assert reply["changes"] and client.get("/api/state").json()["state"]["genre"] == "metal"
    assert client.post("/api/say", json={"text": ""}).status_code == 422
    assert client.get("/audio/../../.env").status_code == 404 and client.get("/audio/nope").status_code == 404
    assert client.post("/api/rate", json={"track_id": "nope", "choice": "a"}).status_code == 404


def test_buttons(client):
    state = lambda: client.get("/api/state").json()  # noqa: E731
    assert client.post("/api/pause").status_code == 200 and state()["paused"]
    assert client.post("/api/resume").status_code == 200 and not state()["paused"]
    assert client.post("/api/play", json={"title": "Who Ate My Leftovers"}).status_code == 200
    now = state()["now"]["track"]
    assert now["title"] == "Who Ate My Leftovers" and client.get(now["url"]).status_code == 200
    assert client.post("/api/seek", json={"track_id": now["id"], "position": 20}).status_code == 200 and state()["now"]["in_at"] == 20
    assert client.post("/api/seek", json={"track_id": "gone", "position": 20}).status_code == 409
    assert client.post("/api/seek", json={"track_id": now["id"], "position": -1}).status_code == 422
    assert client.post("/api/previous").status_code == 200 and state()["now"]["in_at"] < 1
    assert client.post("/api/next").status_code == 200 and state()["now"]["track"]["id"] != now["id"]
    assert client.post("/api/crossfade", json={"seconds": 9}).status_code == 200 and state()["crossfade_s"] == 9
    assert client.post("/api/crossfade", json={"seconds": 60}).status_code == 422
    assert client.post("/api/talking").status_code == 200
    tuned = client.post("/api/tune", json={"genre": "jazz", "station_type": "unhinged", "add_topics": ["my cat"]}).json()
    assert tuned["changes"] and state()["state"]["genre"] == "jazz" and state()["state"]["topics"] == ["my cat"]
    assert client.post("/api/tune", json={"genre": "polka house"}).status_code == 422
    assert client.post("/api/voice", json={"host": "luna", "accent": "../x"}).status_code == 404
    assert client.post("/api/voice", json={"host": "luna", "tone": "full", "accent": "scottish"}).status_code == 200
    for tone in [t for host in state()["voices"].values() for t in host]:
        assert len(tone["samples"]) == 5 and all(client.get(f"/assets/voice/{v}").status_code == 200 for v in tone["samples"].values())
    assert client.get("/assets/voice/nobody").status_code == 404
    assert client.post("/api/remove", json={"track_id": "gone"}).status_code == 404
    title = client.post("/api/save", json={"track_id": state()["now"]["track"]["id"]}).json()["title"]
    assert {"title": title, "kept": True}.items() <= state()["saved"][0].items()
    assert client.post("/api/unsave", json={"title": title}).status_code == 200 and client.post("/api/unsave", json={"title": title}).status_code == 404
    on = state()["now"]["track"]  # taken off the saved songs, it isn't saved any more, still plays, and can be kept after all
    assert not on["saved"] and client.get(on["url"]).status_code == 200
    assert client.post("/api/save", json={"track_id": on["id"]}).status_code == 200 and state()["now"]["track"]["saved"]
    assert client.post("/api/hosts", json={"names": ["luna"], "styles": {"luna": "dry"}}).status_code == 200
    assert [(h["name"], h["style"]) for h in state()["hosts"]] == [("Luna", "dry")]
    assert client.post("/api/hosts", json={"names": ["bob"]}).status_code == 422


def test_designing_a_station(client):
    kit = client.get("/api/kit").json()
    assert "banjo" in kit["instruments"]["Guitars"] and set(kit["hit_or_miss"]) <= {i for g in kit["instruments"].values() for i in g}
    want = {"name": "Porch", "genre": "country", "bpm": 92, "key": "G major", "instruments": ["banjo", "drums"], "lead": "banjo", "singer": "woman", "save": True}
    assert "station: Porch" in client.post("/api/design", json=want).json()["changes"]
    state = client.get("/api/state").json()
    assert state["state"]["lead"] == "banjo" and state["stations"][0]["name"] == "Porch"
    assert client.post("/api/design", json={**want, "key": "H minor"}).status_code == 422 and client.post("/api/design", json={**want, "name": " "}).status_code == 422
    assert client.post("/api/design", json={**want, "bpm": 900}).status_code == 422
    client.post("/api/tune", json={"genre": "jazz"})
    assert client.post("/api/station", json={"name": "Porch"}).json()["changes"] and client.post("/api/station", json={"name": "nope"}).status_code == 404
    assert client.post("/api/station/delete", json={"name": "Porch"}).status_code == 200 and client.post("/api/station/delete", json={"name": "Porch"}).status_code == 404
    assert client.post("/api/rj", json={"mode": "off"}).status_code == 200 and client.get("/api/state").json()["rj"] == "off"
    assert client.post("/api/rj", json={"mode": "loud"}).status_code == 422


def test_talking(client):
    assert client.post("/api/listen", content=b"0" * 20_000).json()["changes"] and client.get("/api/state").json()["state"]["genre"] == "jazz"
    assert client.post("/api/listen", content=b"0" * 10).status_code == 422
    assert client.post("/api/listen", content=b"0" * 2_000_000).status_code == 413


def test_the_words_can_be_read_while_somebody_is_still_talking(client):
    before = client.get("/api/state").json()["state"]
    assert client.post("/api/hearing", content=b"0" * 20_000).json() == {"text": "switch to jazz"}
    assert client.post("/api/hearing", content=b"").json() == {"text": ""} and client.post("/api/hearing", content=b"0" * 2_000_000).status_code == 413
    assert client.get("/api/state").json()["state"] == before  # nobody acts on it


def test_the_bot_can_be_switched_from_the_radio(client, monkeypatch):
    assert client.get("/api/discord").json() == {"here": False} and client.post("/api/discord/start").status_code == 503  # not inside the app
    asked = []
    async def desk(method, path):
        asked.append((method, path))
        return {"ok": True} if method == "POST" else {"token": True, "state": "starting", "trouble": "", "name": "Bot", "playing": [], "servers": [], "link": "https://discord.com/x"}
    monkeypatch.setattr("app.main.ask_the_app", desk)
    assert client.post("/api/discord/start").json() == {"here": True, "token": True, "state": "starting", "trouble": "", "name": "Bot", "playing": [], "servers": []}
    assert asked[0] == ("POST", "/api/discord/start") and client.post("/api/discord/forget").status_code == 422
    assert client.post("/api/discord/stop", headers={"Origin": "https://evil.com"}).status_code == 403


def test_live_updates(client):
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["kind"] == "snapshot"
        client.post("/api/say", json={"text": "faster"})
        while ws.receive_json()["kind"] != "heard":
            pass


def test_other_websites_and_hosts_are_refused(client):
    evil = {"origin": "https://evil.example"}
    assert client.post("/api/say", json={"text": "faster"}, headers=evil).status_code == 403
    assert client.get("/api/state", headers={"host": "evil.example"}).status_code == 400
    with pytest.raises(Exception):
        with client.websocket_connect("/ws", headers=evil) as ws:
            ws.receive_json()


def acestep(status=1, seen=None, heard=()):
    """A stand-in for the music server."""
    heard = list(heard)
    async def answer(request):
        if seen is not None:
            seen.append((request.method, request.url.path, request.content))
        path = request.url.path
        if path == "/release_task":
            return httpx.Response(200, json={"data": {"task_id": "t1"}})
        if path == "/query_result":
            result = json.dumps([{"file": "/v1/audio?path=C%3A%2Ftmp%2Fa.flac"}])
            return httpx.Response(200, json={"data": [{"status": status, "result": result if status == 1 else "[]"}]})
        if path == "/radio/song":
            assert request.url.params["path"] == "C:/tmp/a.flac"
            return httpx.Response(200, json={"lines": [{"text": "hi", "start": 1, "end": 2}], "vocal_db": [-20], "band": "C:/tmp/a.band.flac"})
        if path == "/radio/heard":
            return httpx.Response(200, json={"heard": heard.pop(0)}) if heard else httpx.Response(404)
        return httpx.Response(200, content=b"fLaC")
    return AceStep("http://music", transport=httpx.MockTransport(answer))


async def test_acestep_fetches_the_song_and_tidies_up(tmp_path):
    seen = []
    song = await acestep(seen=seen).generate(SongRequest(state=StationState(), seconds=90, lyrics=Lyrics(title="Hi", text="[verse]\nhi there")), tmp_path)
    assert song.path.read_bytes() == b"fLaC" and song.band.read_bytes() == b"fLaC" and song.vocal_db == [-20] and song.lyric_lines
    assert seen[-1][:2] == ("DELETE", "/radio/song")
    body = json.loads(seen[0][2])
    assert body["thinking"] is False and "hi there" in body["lyrics"] and body["use_random_seed"] is False
    seen.clear()
    await acestep(seen=seen).generate(SongRequest(state=StationState(station_type="instrumental")), tmp_path)
    assert json.loads(seen[0][2])["lyrics"] == "[Instrumental]"


@pytest.mark.parametrize("heard,takes,kept", [([0.2], 1, 0.2), ([0.001, 0.3], 2, 0.3), ([0.02, 0.001], 2, 0.02), ([None], 1, None), ([], 1, None)])
async def test_a_song_without_its_instrument_gets_one_more_take(tmp_path, heard, takes, kept):
    seen = []
    song = await acestep(seen=seen, heard=heard).generate(SongRequest(state=StationState(lead="banjo", instruments=("banjo",)), seed=5), tmp_path)
    assert song.star_heard == kept
    assert [json.loads(b)["seed"] for _, path, b in seen if path == "/release_task"] == [5, 6][:takes]
    assert {f.name for f in tmp_path.iterdir()} == {song.path.name, song.band.name}  # the other take is gone


async def test_one_bad_answer_does_not_lose_a_song(tmp_path, monkeypatch):
    monkeypatch.setattr("app.providers.acestep.POLL_S", 0.01)
    good, asked = acestep()._http._transport, []

    async def shaky(request):
        if request.url.path == "/query_result":
            asked.append(1)
            if len(asked) < 3:
                raise httpx.ReadError("hung up")
        return await good.handle_async_request(request)
    song = await AceStep("http://music", transport=httpx.MockTransport(shaky)).generate(SongRequest(state=StationState()), tmp_path)
    assert song.path.exists() and len(asked) == 3


async def test_acestep_failures(tmp_path, monkeypatch):
    with pytest.raises(ProviderError, match="song failed"):
        await acestep(status=2).generate(SongRequest(state=StationState()), tmp_path)
    monkeypatch.setattr("app.providers.acestep.time_limit", lambda *a: 0.1)
    monkeypatch.setattr("app.providers.acestep.POLL_S", 0.02)
    stuck = acestep(status=0)
    with pytest.raises(ProviderError, match="no song after"):
        await stuck.generate(SongRequest(state=StationState()), tmp_path)
    assert stuck._abandoned == "t1"  # the next song waits for it

    async def refuse(request):
        raise httpx.ConnectError("refused")
    with pytest.raises(NotReady):
        await AceStep("http://music", transport=httpx.MockTransport(refuse)).generate(SongRequest(state=StationState()), tmp_path)


def test_saved_songs_can_be_lined_up_renamed_and_downloaded(client):
    state = lambda: client.get("/api/state").json()  # noqa: E731
    title = client.post("/api/save", json={"track_id": state()["now"]["track"]["id"]}).json()["title"]
    assert client.post("/api/rename", json={"title": title, "new": "  My   tune "}).json() == {"title": "My tune"}
    assert client.post("/api/rename", json={"title": "nope", "new": "x"}).status_code == 409
    assert client.post("/api/rename", json={"title": "My tune", "new": ""}).status_code == 422
    got = client.get("/api/download", params={"title": "My tune"})
    assert got.headers["content-type"] == "audio/mpeg" and 'filename="My tune.mp3"' in got.headers["content-disposition"] and len(got.content) > 100_000
    assert client.get("/api/download", params={"title": "../.env"}).status_code == 404
    assert client.post("/api/queue", json={"title": "Last Exit Open"}).json() == {"title": "Last Exit Open"}
    assert state()["queue"][0]["title"] == "Last Exit Open"
    assert client.post("/api/queue", json={"title": "Slow Elevator", "first": True}).status_code == 200
    ids = [t["id"] for t in state()["queue"]]
    assert client.post("/api/order", json={"ids": ids[::-1]}).status_code == 200 and [t["id"] for t in state()["queue"]] == ids[::-1]
    assert client.post("/api/alike", json={"title": "Teeth of the Storm"}).json()["changes"] and client.post("/api/alike", json={"title": "nope"}).status_code == 404
    assert client.post("/api/queue/clear").json() == {"removed": 2}
    assert client.post("/api/calibrate", json={"two_takes": True}).status_code == 200 and state()["two_takes"]


@pytest.mark.parametrize("title, name", [("Dead Battery", "Dead Battery"), ('What? "Now"/Later', "What Now Later"), ("..", "song"), ("con", "con song"), ("Señor Rain", "Señor Rain"), ("Mr. T.", "Mr. T"), ("a\r\nb", "a b")])
def test_downloads_are_named_after_the_song(title, name):
    assert file_name(title) == name
