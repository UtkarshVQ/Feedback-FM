import pytest

from app import lyrics
from app.models import Lyrics, StationState
from app.providers.base import NotReady, ProviderError
from app.providers.mock_language import MockLanguage
from app.songbook import Songbook

ONE = "[Verse 1]\nThe kettle is on in your mother's flat\nA coat on the chair and a hole in the hat\n\n[Chorus]\nStay for the kettle, stay for the rain\nHold on, hold on"
OTHER = "[Verse 1]\nA ferry goes out with the band still on deck\nThe drummer is green and the singer's a wreck\n\n[Chorus]\nTurn it around, we forgot the bass\nHold on, hold on"


def test_the_same_words_are_noticed_under_any_name(tmp_path):
    book = Songbook(tmp_path / "songbook.json")
    assert book.new and not book.heard(Lyrics(title="Kettle", text=ONE))
    book.add(("Kettle", ONE))
    book = Songbook(tmp_path / "songbook.json")  # after a restart too
    assert not book.new
    assert book.heard(Lyrics(title="Another Name", text=ONE.replace("[Verse 1]", "[Verse 1 - rap]").upper().replace("[VERSE 1 - RAP]", "[Verse 1]").replace("[CHORUS]", "[Chorus]")))
    assert book.heard(Lyrics(title="kettle! (2)", text=OTHER))
    assert not book.heard(Lyrics(title="Ferry", text=OTHER))  # "hold on, hold on" is nobody's


def test_spare_words_are_used_once_and_have_to_be_new(tmp_path):
    book = Songbook(tmp_path / "songbook.json")
    assert book.put_by(Lyrics(title="Kettle", text=ONE), False, False)
    assert not book.put_by(Lyrics(title="Kettle Again", text=ONE), False, False)
    assert book.put_by(Lyrics(title="Ferry", text=OTHER), False, True)
    book = Songbook(tmp_path / "songbook.json")
    assert book.spare(comedy=True, rapped=False) is None
    assert book.spare(False, True).title == "Ferry" and book.spare(False, True).title == "Ferry"  # still there until it's made
    book.add(("Ferry", OTHER))
    assert book.spare(False, True).title == "Kettle"
    book.add(("Kettle", ONE))
    assert book.spare(False, True) is None and "Kettle" in book.titles()


@pytest.mark.parametrize("bad", ["", "[]", "{", '{"songs": 3, "spares": []}', '{"songs": [{}], "spares": []}'])
def test_a_damaged_songbook_does_not_stop_the_radio(tmp_path, bad):
    (tmp_path / "songbook.json").write_text(bad)
    assert Songbook(tmp_path / "songbook.json").titles() == []


async def test_stock_lyrics_run_out_instead_of_repeating():
    lang, used = MockLanguage(), []
    with pytest.raises(ProviderError):
        for seed in range(100):
            used.append((await lang.write_lyrics(StationState(genre=["funk", "metal"][seed % 2]), 135, seed, used)).title)
    assert len(used) == len(set(used)) == len(lyrics.load("radio"))


def test_none_of_the_songs_that_come_with_the_radio_share_words():
    from app.library import Library
    book = Songbook()
    for s in Library().fallbacks:
        if s.lyrics:
            assert not book.heard(Lyrics(title=s.title, text=s.lyrics)), s.title
            book.add((s.title, s.lyrics))
    stock = Songbook()
    for kind in ("radio", "comedy"):
        for s in lyrics.load(kind):
            assert not stock.heard(Lyrics(title=s.title, text=s.text)), s.title
            stock.add((s.title, s.text))
