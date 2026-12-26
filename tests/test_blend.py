import json
import random

import pytest

from app.arrange import arrange
from app.blend import genre_of, genres, in_words, instruments, led, merged, with_balance
from app.genres import GENRES, INSTRUMENT_GROUPS, OPPOSITES
from app.models import StatePatch, StationState
from app.prompts import style_prompt
from app.state import apply_patch
from app.taste import Taste
from tests.test_main import client  # noqa: F401

MIX = {"rock": 0.6, "jazz": 0.4}


def on(state=None, **change):
    return apply_patch(state or StationState(), StatePatch(**change))[0]


def test_a_mix_keeps_the_biggest_five_as_shares_of_one():
    mix = genres({"rock": 6, "jazz": 3, "pop": 2, "metal": 1, "trap": 2, "disco": 0.9, "polka house": 50})
    assert [name for name, _ in mix] == ["rock", "jazz", "pop", "trap", "metal"] and sum(w for _, w in mix) == pytest.approx(1, abs=0.02)
    assert genres({"rock": 0.97, "jazz": 0.03}) == (("rock", 1.0),)
    assert genres({"for you": 1}) == (("for you", 1.0),)
    assert instruments({"rock": 1, "banjo": float("nan")}) == ()


@pytest.mark.parametrize("a, b", [("country", "techno"), ("reggae", "drum and bass"), ("ambient", "metal"), ("rock", "jazz")])
def test_the_tempo_lies_between_the_two_or_their_half_or_double_time(a, b):
    first, second = GENRES[a].bpm, GENRES[b].bpm
    bpm = merged(genres({a: 0.5, b: 0.5})).bpm
    assert any(min(first, x) - 1 <= bpm <= max(first, x) + 1 for x in (second / 2, second, second * 2))
    assert first / 1.7 < bpm < first * 1.7


def test_every_pair_makes_a_band_that_can_play():
    for a in GENRES:
        for b in GENRES:
            if a == b:
                continue
            g = merged(genres({a: 0.55, b: 0.45}))
            assert 2 <= len(g.instruments) <= 6 and len(set(g.instruments)) == len(g.instruments)
            assert sum(i in INSTRUMENT_GROUPS["Bass"] for i in g.instruments) <= 1, (a, b)
            assert not any(x in g.moods for m in g.moods for x in OPPOSITES.get(m, [])), (a, b)


def test_a_mix_of_genres_with_drums_has_drums_and_a_bass():
    rng, loud = random.Random(0), [g for g in GENRES if "drums" in GENRES[g].instruments and set(GENRES[g].instruments) & set(INSTRUMENT_GROUPS["Bass"])]
    for n in (2, 3, 4, 5) * 200:
        band = merged(genres({g: rng.uniform(0.2, 1) for g in rng.sample(loud, n)})).instruments
        assert "drums" in band and len(set(band) & set(INSTRUMENT_GROUPS["Bass"])) == 1 and len(band) <= 6


def test_both_genres_reach_the_music_model():
    s = on(blend=MIX)
    assert s.genre == "rock" and in_words(s) == "rock and jazz"
    for seed in range(20):
        prompt = style_prompt(s, arrange(s, Taste(), random.Random(seed)))
        assert "rock" in prompt and "jazz" in prompt


def test_the_genres_take_turns_at_the_front_as_often_as_the_dot_says():
    s, fronts = on(blend={"rock": 0.7, "jazz": 0.3}), []
    for _ in range(20):
        fronts.append(led(s, fronts[-10:]).genre)
    assert fronts[0] == "rock" and 5 <= fronts.count("jazz") <= 7
    even = on(blend={"metal": 0.5, "disco": 0.5})
    assert led(even, ["metal"]).genre == "disco" and led(even, ["metal", "disco"]).genre == "metal"
    turned = led(s.model_copy(update={"bpm": 90}), ["rock"])
    assert turned.genre == "jazz" and turned.bpm == 90 and dict(turned.blend).keys() == {"rock", "jazz"}
    assert led(s, [], first="jazz").genre == "jazz"


def test_any_five_genres_mix_but_a_song_only_has_two():
    wanted = {"jazz": 0.4, "pop": 0.25, "trap": 0.2, "metal": 0.1, "bossa nova": 0.05}
    s, fronts, seen, rng = on(blend=wanted), [], set(), random.Random(1)
    assert len(s.blend) == 5
    for _ in range(60):
        song = led(s, fronts[-10:], rng)
        assert len(song.blend) == 2 and song.genre == song.blend[0][0] and song.blend[0][1] >= 0.55
        fronts.append(song.genre)
        seen |= set(dict(song.blend))
    assert seen == set(wanted) and fronts.count("jazz") > fronts.count("pop") > fronts.count("metal")


def test_typing_a_genre_ends_the_mix():
    s = on(on(blend=MIX), genre="metal")
    assert s.genre == "metal" and s.blend == () and genre_of(s) is GENRES["metal"]


def test_instruments_come_forward_and_go_back():
    s = on(on(genre="country"), balance={"banjo": 0.7, "flute": 0.3})
    assert s.lead == "banjo" and s.instruments[:2] == ("banjo", "flute")
    assert on(s, blend=MIX).balance == s.balance  # moving on the other mixer keeps the band
    back = on(s, balance={})
    assert back.balance == () and not back.lead and set(back.instruments) == set(GENRES["country"].instruments)
    assert with_balance(["drums", "piano"], instruments({"banjo": 1, "flute": 1, "tuba": 1}))[1] == ""  # an even split has no star


def test_the_mixer_over_http(client):  # noqa: F811
    state = lambda: client.get("/api/state").json()["state"]  # noqa: E731
    assert client.post("/api/tune", json={"blend": MIX}).status_code == 200
    assert dict(state()["blend"]) == MIX
    assert client.post("/api/tune", json={"balance": {"banjo": 1}}).status_code == 200 and state()["lead"] == "banjo"
    for bad in ({"polka house": 1}, {}, {"rock": -1}, {"rock": "loud"}):
        assert client.post("/api/tune", json={"blend": bad}).status_code == 422, bad
    # Saved as a station, left, and come back to
    assert client.post("/api/design", json={**state(), "name": "Smoky", "save": True}).status_code == 200
    client.post("/api/tune", json={"genre": "metal"})
    assert not state()["blend"]
    assert client.post("/api/station", json={"name": "Smoky"}).status_code == 200
    assert dict(state()["blend"]) == MIX and dict(state()["balance"]) == {"banjo": 1} and json.dumps(state())
