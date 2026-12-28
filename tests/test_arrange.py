import random

from app.arrange import GUESTS, KINDS, allowed, arrange, banned_in, settle_genre
from app.genres import GENRES, INSTRUMENTS
from app.models import Arrangement, StatePatch, StationState
from app.prompts import LONGEST, style_prompt, with_solo
from app.state import apply_patch
from app.station import EVERYTHING
from app.taste import Taste


def test_every_genre_and_instrument_has_choices():
    assert set(GUESTS) == set(GENRES)
    assert set(INSTRUMENTS) - {"guitar"} <= set(KINDS)
    assert all(soft and hard for soft, hard in KINDS.values())


def test_a_synth_is_any_kind_of_synth():
    s, rng = StationState(), random.Random(0)
    assert len({arrange(s, Taste(), rng).parts["synth"] for _ in range(60)}) >= 5


def test_bans_hold_for_everything_the_band_adds():
    s, rng = StationState(genre="country", instruments=("acoustic guitar", "bass"), exclusions=("banjo", "piano")), random.Random(1)
    assert not any(banned_in(arrange(s, Taste(), rng).described(), s.exclusions) for _ in range(80))
    assert not allowed("honky-tonk piano, brushed drums", s) and allowed("fiddle, brushed drums", s)
    assert not allowed("fiddle, brushed drums", s, star="saxophone") and allowed("smoky tenor sax, brushes", s, star="saxophone")


def test_unusual_instruments_take_turns_in_front():
    s, rng = StationState(genre="trap", instruments=("synth", "drums", "saxophone", "pedal steel")), random.Random(2)
    assert {arrange(s, Taste(), rng).star for _ in range(30)} == {"saxophone", "pedal steel"}
    prompt = style_prompt(s, Arrangement(star="saxophone", parts={"saxophone": "smoky tenor saxophone"}))
    assert prompt.startswith("saxophone solo, smoky tenor saxophone") and "Prominent saxophone melody" in prompt


def test_prompts_fit_and_say_what_was_asked():
    rng = random.Random(3)
    for name, g in GENRES.items():
        s = StationState(genre=name, bpm=g.bpm, key=g.key, moods=("dark", "calm", "sad"), instruments=(*g.instruments, "saxophone")[-6:], sound="x " * 70)
        assert len(style_prompt(s, arrange(s, Taste(), rng))) <= LONGEST
    assert "double-time" in style_prompt(StationState(genre="synthwave", bpm=140)) and "half-time" in style_prompt(StationState(bpm=75))
    assert "shout" not in style_prompt(StationState(genre="metal", exclusions=("shouting",))).lower()


def test_for_you_leans_towards_what_they_like():
    taste, rng = Taste(), random.Random(4)
    for i in range(6):
        taste.rate(f"a{i}", "A", True, ["genre:jazz"])
        taste.rate(f"b{i}", "B", False, ["genre:metal"])
    picks = [settle_genre(EVERYTHING, taste, rng).genre for _ in range(600)]
    assert picks.count("jazz") > 3 * picks.count("metal") and len(set(picks)) > 20  # still a bit of everything
    s = apply_patch(EVERYTHING, StatePatch(bpm=170, add_instruments=["flute"]))[0]
    song = settle_genre(s, Taste(), rng)
    assert song.bpm == 170 and "flute" in song.instruments and GENRES[song.genre].bpm > 125


def test_taste_is_kept_forgotten_and_needs_more_than_one_thumb(tmp_path):
    t = Taste(tmp_path / "taste.json")
    t.rate("1", "One", True, ["genre:jazz", "tempo:slow"])
    assert t.learnt()["likes"] == []
    t.rate("2", "Two", True, ["genre:jazz"])
    t.rate("3", "Three", False, ["part:slap bass"])
    t.rate("4", "Four", False, ["part:slap bass"])
    again = Taste(tmp_path / "taste.json")
    assert again.learnt() == {"likes": ["jazz"], "dislikes": ["slap bass"]} and again.said("1") is True
    again.rate("1", "One", None, [])
    assert again.said("1") is None
    again.forget()
    assert Taste(tmp_path / "taste.json").ratings == []
    (tmp_path / "taste.json").write_text("[1, {]", encoding="utf-8")
    assert Taste(tmp_path / "taste.json").ratings == []


def test_a_banned_instrument_is_not_described_either():
    s = apply_patch(StationState(sound="filtered disco loops, robotic vocoder hook"), StatePatch(exclude=["vocoder"]))[0]
    assert s.sound == "filtered disco loops"
    s = apply_patch(StationState(), StatePatch(exclude=["vocoder"], sound="dry funk without vocoder, slow bass"))[0]
    assert s.sound == "dry funk without vocoder, slow bass"


def test_the_star_opens_the_song_and_gets_a_solo():
    song = "[Intro]\n\n[Verse 1]\nhi\n\n[Chorus]\nla\n\n[Chorus]\nla\n\n[Outro]"
    assert with_solo(song, "") == song
    assert with_solo(song, "banjo") == "[Intro - banjo]\n\n[Verse 1]\nhi\n\n[Chorus]\nla\n\n[Banjo Solo]\n\n[Chorus]\nla\n\n[Outro]"
    assert with_solo("[Verse]\nhi", "tuba").startswith("[Intro - tuba]\n\n[Verse]\nhi")
