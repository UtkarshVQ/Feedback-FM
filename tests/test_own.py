import asyncio
import random

import pytest

from app import blend, rules_parser
from app.arrange import arrange, names_in, settle_genre
from app.genres import ADDED, FOR_YOU, GENRES, INSTRUMENT_GROUPS, INSTRUMENTS, NEAREST, PUT_AWAY
from app.library import far
from app.models import StatePatch, StationState
from app.own import INSTRUMENTS_WE_CAN_ADD, STYLES, Own, described
from app.prompts import style_prompt
from app.providers.base import ProviderError
from app.state import apply_patch
from app.taste import Taste


@pytest.fixture(autouse=True)
def as_it_was():
    """Additions go into the shared tables, so take them out again."""
    tables = [GENRES, INSTRUMENTS, INSTRUMENT_GROUPS, NEAREST]
    before = [dict(t) for t in tables]
    yield
    for t, b in zip(tables, before):
        t.clear()
        t.update(b)
    PUT_AWAY.clear()
    rules_parser.learn_words()


class Knows:
    async def describe_genre(self, name, near, moods, instruments):
        return {"bpm": 112, "key": "E minor", "moods": ["Dreamy", "loud"], "sound": "walls of blurred sound, slow heavy groove, like Radiohead", "voice": "hushed vocal buried in the mix",
                "band": [{"instrument": "electric guitar", "how": "swirling fuzz guitars"}, {"instrument": "bass", "how": "droning bass"}, {"instrument": "laser harp", "how": "bright"}, {"instrument": "drums", "how": ""}]}


class Down:
    async def describe_genre(self, *_):
        raise ProviderError("busy")


def add(own, kind, name, language=None):
    return asyncio.run(own.add(kind, name, language))


def test_the_list_is_worth_choosing_from():
    assert {"shoegaze", "bluegrass", "qawwali", "dubstep", "phonk", "city pop"} <= STYLES.keys() and {"sitar", "harp", "cello"} <= set(INSTRUMENTS_WE_CAN_ADD)
    assert not {"melancholic", "korean", "festive", "80s", *GENRES} & STYLES.keys() and set(STYLES.values()) <= GENRES.keys()
    assert not set(INSTRUMENTS_WE_CAN_ADD) & INSTRUMENTS.keys()


def test_a_genre_described_by_the_ai(tmp_path):
    own = Own(tmp_path / "own.json")
    assert add(own, "genres", "Shoe-Gaze", Knows()) == "shoegaze"
    g = GENRES["shoegaze"]
    assert (g.bpm, g.key, g.moods, g.instruments) == (112, "E minor", ["dreamy"], ["electric guitar", "bass", "drums"])
    assert g.sound.startswith("shoegaze, walls") and "Radiohead" not in g.sound and "drums" not in g.detail
    state, changes = apply_patch(StationState(), StatePatch(genre="shoegaze"))
    assert state.bpm == 112 and changes and "shoegaze" in style_prompt(state, arrange(state, Taste(tmp_path / "t.json"), random.Random(1)))
    mixed, _ = apply_patch(StationState(), StatePatch(blend={"shoegaze": 0.5, "jazz": 0.5}))
    assert {g for g, _ in mixed.blend} == {"shoegaze", "jazz"} and blend.merged(mixed.blend).bpm > 112
    assert rules_parser.GENRE_RE.search("play some shoegaze") and far("indie rock", {"shoegaze": 1.0}) < far("jazz", {"shoegaze": 1.0})


def test_without_the_ai_it_borrows_from_the_nearest(tmp_path):
    for name, language in (("bluegrass", None), ("dubstep", Down())):
        own = Own(tmp_path / "own.json")
        assert add(own, "genres", name, language) == name
        near = GENRES[STYLES[name]]
        assert GENRES[name].bpm == near.bpm and GENRES[name].instruments == near.instruments and GENRES[name].sound.startswith(name)
    assert described("shoegaze", {"bpm": "fast", "key": "H", "moods": 3 and ["x"], "band": ["x"], "sound": None}).bpm == GENRES["indie rock"].bpm


def test_only_what_the_music_model_knows(tmp_path):
    own = Own(tmp_path / "own.json")
    assert add(own, "genres", "asdfgh") is None and add(own, "genres", "sitar") is None and add(own, "instruments", "kazoo cannon") is None
    assert not (tmp_path / "own.json").exists()


def test_an_instrument(tmp_path):
    own = Own(tmp_path / "own.json")
    assert add(own, "instruments", "Sitar") == "sitar" and INSTRUMENT_GROUPS[ADDED] == ["sitar"]
    assert names_in("a droning sitar and a bass") == {"sitar", "bass"}
    state, _ = apply_patch(StationState(), StatePatch(balance={"sitar": 1.0}))
    assert state.lead == "sitar" and "sitar solo" in style_prompt(state)


def test_kept_and_put_away(tmp_path):
    own = Own(tmp_path / "own.json")
    add(own, "genres", "shoegaze", Knows())
    add(own, "instruments", "harp")
    del GENRES["shoegaze"]
    again = Own(tmp_path / "own.json")  # the next time the radio starts
    assert GENRES["shoegaze"].bpm == 112 and again.shown() == {"genres": ["shoegaze"], "instruments": ["harp"]}
    assert again.put_away("genres", "shoegaze") and not again.put_away("genres", "pop") and again.shown()["genres"] == []
    assert "shoegaze" in GENRES  # an old station may still play it, but "anything" doesn't
    rng = random.Random(1)
    assert all(settle_genre(StationState(genre=FOR_YOU), Taste(tmp_path / "t.json"), rng).genre != "shoegaze" for _ in range(400))
    assert add(again, "genres", "shoegaze") == "shoegaze" and GENRES["shoegaze"].bpm == 112 and "shoegaze" not in PUT_AWAY
    (tmp_path / "own.json").write_text("{broken")
    assert Own(tmp_path / "own.json").shown() == {"genres": [], "instruments": []}


def test_from_the_page(tmp_path):
    from fastapi.testclient import TestClient

    from app.config import Providers
    from app.main import create_app
    from app.providers.mock_language import MockLanguage
    from app.providers.mock_music import MockMusic
    from app.providers.mock_speech import MockSpeech
    from app.station import Station
    with TestClient(create_app(Station(Providers(MockMusic(), MockLanguage(), MockSpeech()), folder=tmp_path))) as c:
        assert c.post("/api/tune", json={"genre": "phonk"}).status_code == 422
        assert c.post("/api/add", json={"kind": "genres", "name": "phonk"}).json() == {"name": "phonk"}
        assert c.post("/api/add", json={"kind": "genres", "name": "zzz"}).status_code == 404 and c.post("/api/add", json={"kind": "songs", "name": "phonk"}).status_code == 422
        kit = c.get("/api/kit").json()
        assert "phonk" in kit["genres"] and kit["own"]["genres"] == ["phonk"] and kit["nearest"]["phonk"] == "trap" and "shoegaze" in kit["more"]["genres"]
        assert c.post("/api/tune", json={"blend": {"phonk": 0.6, "jazz": 0.4}}).json()["changes"]
        assert c.post("/api/put-away", json={"kind": "genres", "name": "phonk"}).status_code == 200 and "phonk" not in c.get("/api/kit").json()["genres"]
        assert c.post("/api/put-away", json={"kind": "genres", "name": "phonk"}).status_code == 404
        assert c.get("/api/state").json()["state"]["genre"] == "phonk"
