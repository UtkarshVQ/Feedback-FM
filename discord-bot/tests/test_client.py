"""The commands, with a stand-in for Discord."""
import asyncio
from types import SimpleNamespace as Thing
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot import client as module
from bot.client import Bot, Room, answer, card, plain, words_of
from bot.station import NotThere, Song

SONG = Song("one", "One *More* @everyone", "jazz", 125, 1, 100, "C major", "[verse]\nLa la\n\n\n\n[chorus - loud]\nHey")
LINK = "https://blue-cat-sings.trycloudflare.com"


class FakeStation:
    wrong = None

    def __init__(self, address, mixer, code=""):
        self.code, self.remote, self.talks, self.liked, self.control = code, False, False, None, AsyncMock(return_value=True)
        self.address, self.mixer, self.song, self.coming, self.paused, self.hosts, self.listeners, self.together = address, mixer, SONG, None, False, ["Luna"], 1, False
        self.queue, self.songs, self.closed = [("Two", "Ann")], [("k1", "Slow Elevator")], False
        self.ask = AsyncMock(return_value={"state": "waiting", "words": "jazz", "seconds": 0})
        self.add = AsyncMock(return_value={"state": "added", "words": "Slow Elevator", "seconds": 0})
        self.skip, self.introduce = AsyncMock(return_value=True), AsyncMock()

    async def open(self):
        if self.wrong:
            raise NotThere(self.wrong)

    async def close(self):
        self.closed = True


@pytest.fixture
async def world(monkeypatch):
    monkeypatch.setattr(module, "Station", FakeStation)
    monkeypatch.setattr(FakeStation, "wrong", None)
    bot = Bot()
    bot.loop = asyncio.get_running_loop()
    bot.change_presence = AsyncMock()
    guild = Thing(id=1, name="My Server!", me=Thing(voice=None))
    channel = MagicMock(spec=discord.VoiceChannel, mention="#music", bitrate=64000)
    channel.members = []
    channel.permissions_for.return_value = discord.Permissions(view_channel=True, connect=True, speak=True)
    voice = MagicMock(channel=channel)
    voice.disconnect = AsyncMock()
    voice.is_playing.return_value = True
    channel.connect = AsyncMock(return_value=voice)
    w = Thing(bot=bot, guild=guild, channel=channel, voice=voice)

    def person(id_=7, inside=True):
        p = Thing(id=id_, bot=False, display_name="Bob", voice=Thing(channel=channel) if inside else None)
        if inside:
            channel.members.append(p)
        return p

    def interaction(who):
        i = MagicMock(guild_id=1, guild=guild, user=who, channel=MagicMock())
        message = MagicMock(edit=AsyncMock(), delete=AsyncMock())
        i.channel.fetch_message = AsyncMock(return_value=message)
        i.is_expired.return_value = False
        i.response.is_done.side_effect = lambda: i.response.defer.await_count > 0
        for f in ("defer", "send_message", "send_modal"):
            setattr(i.response, f, AsyncMock())
        i.followup.send = AsyncMock(return_value=Thing(id=5))
        w.last = i
        return i

    def said(i):
        all_of_it = [*i.response.send_message.await_args_list, *i.followup.send.await_args_list]
        return " ".join(str(x.args[0]) if x.args else f"{x.kwargs['embed'].title} {x.kwargs['embed'].description}" for x in all_of_it)

    async def press(what, who):
        i = interaction(who)
        await next(b for b in module.Panel(bot.press, {}).children if b.custom_id == f"feedback:{what}").callback(i)
        return said(i)

    async def do(command, who, **options):
        """What the person who typed it gets to read."""
        i = interaction(who)
        c = bot.tree.get_command(command)
        try:
            await c.callback(i, **options)
        except Exception as e:
            await bot.tree.on_error(i, e if isinstance(e, module.Sorry) else discord.app_commands.CommandInvokeError(c, e))
        return said(i)
    w.person, w.do, w.press = person, do, press
    yield w


async def test_plays_deafened_and_leaves(world):
    ann = world.person()
    assert "One" in await world.do("play", ann, link=LINK)
    assert world.channel.connect.await_args.kwargs["self_deaf"] is True
    room = world.bot.rooms[1]
    assert room.station.address == LINK and isinstance(world.voice.play.call_args.args[0], module.Sound)
    assert await world.do("stop", ann) == "Stopped by Bob."
    assert room.station.closed and not world.bot.rooms and world.voice.disconnect.await_count == 1


async def test_only_stations_and_only_from_a_voice_channel(world):
    ann = world.person()
    assert "isn't a link" in await world.do("play", ann, link="http://192.168.1.1/admin")
    assert "Join a voice channel" in await world.do("play", world.person(8, inside=False), link=LINK)
    world.channel.permissions_for.return_value = discord.Permissions.none()
    assert "not allowed" in await world.do("play", ann, link=LINK)
    assert not world.bot.rooms and not world.channel.connect.await_count


async def test_a_dead_link_doesnt_bring_it_in_or_stop_what_plays(world, monkeypatch):
    ann = world.person()
    monkeypatch.setattr(FakeStation, "wrong", "That station isn't on the air.")
    assert "on the air" in await world.do("play", ann, link=LINK)
    assert not world.bot.rooms and not world.channel.connect.await_count
    monkeypatch.setattr(FakeStation, "wrong", None)
    await world.do("play", ann, link=LINK)
    first = world.bot.rooms[1].station
    monkeypatch.setattr(FakeStation, "wrong", "That station isn't on the air.")
    await world.do("play", ann, link="https://red-dog-sings.trycloudflare.com")
    assert world.bot.rooms[1].station is first and not first.closed


async def test_another_link_takes_over(world):
    ann = world.person()
    await world.do("play", ann, link=LINK)
    first = world.bot.rooms[1].station
    await world.do("play", ann, link="https://red-dog-sings.trycloudflare.com")
    assert first.closed and world.bot.rooms[1].station.address.startswith("https://red-dog") and world.channel.connect.await_count == 1
    assert world.voice.source.mixer is world.bot.rooms[1].station.mixer


async def test_what_people_elsewhere_on_the_server_can_do(world):
    await world.do("play", world.person(), link=LINK)
    bob = world.person(8, inside=False)
    for command, options in (("stop", {}), ("request", {"what": "jazz"}), ("volume", {"percent": 5}), ("add", {"song": "k1"})):
        assert "where it's playing" in await world.do(command, bob, **options)
    assert "where it's playing" in await world.press("request", bob) and "where it's playing" in await world.press("stop", bob)
    world.bot.rooms[1].station.remote = True
    assert await world.do("skip", bob) == "Skipped by Bob."
    assert "La la" in await world.do("lyrics", bob) and "La la" in await world.press("lyrics", bob)
    world.channel.members.clear()  # nobody left to mind
    assert await world.press("stop", bob) == "Stopped by Bob." and not world.bot.rooms


async def test_a_request_is_answered_twice(world):
    ann = world.person()
    await world.do("play", ann, link=LINK)
    assert "Sent: **jazz**" in await world.do("request", ann, what="some jazz")
    asked, room = world.last, world.bot.rooms[1]
    room.station.on_news({"state": "coming", "words": "jazz", "seconds": 0})
    await asyncio.sleep(.01)
    assert "Picked: **jazz**" in asked.followup.send.await_args.args[0]


async def test_with_the_hosts_link_it_is_a_talk_with_the_rj(world):
    ann = world.person()
    await world.do("play", ann, link=f"{LINK}/#remote=abcdefghijklmnopqrstuvwx")
    station = world.bot.rooms[1].station
    station.talks = True
    station.say = AsyncMock(return_value={"state": "said", "words": "", "seconds": 0, "lines": [("Luna", "English *again*.")], "changes": ["sung in: Hindi \u2192 English"], "notes": [], "when": "from the next song"})
    words = await world.do("request", ann, what="english lyrics, not hindi")
    station.ask.assert_not_awaited()
    assert words.splitlines() == ["**Bob:** english lyrics, not hindi", r"**Luna:** English \*again\*.", "-# sung in: Hindi \u2192 English \u00b7 from the next song"]
    station.say.return_value = {"state": "busy", "words": "", "seconds": 0}
    assert "catch up" in await world.do("request", ann, what="jazz")


async def test_the_buttons_are_the_hosts_controls(world, monkeypatch):
    ann, clock = world.person(), [1000.]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    await world.do("play", ann, link=f"{LINK}/#remote=abcdefghijklmnopqrstuvwx")
    room = world.bot.rooms[1]
    station = room.station
    assert station.code == "abcdefghijklmnopqrstuvwx" and station.address == LINK
    station.remote = True

    async def press(what):
        clock[0] += 5
        assert await world.press(what, ann) == ""
        return station.control.await_args.args[0]
    assert [await press(w) for w in ("next", "previous", "pause", "like", "dislike")] == ["next", "previous", "pause", "like", "dislike"]
    assert room.last == "Not for Bob"
    station.paused, station.liked = True, True
    assert await press("pause") == "resume" and await press("like") == "unlike" and await press("dislike") == "dislike"
    assert not room.mixer.held
    before = station.control.await_count
    clock[0] += 5
    await world.press("next", ann)  # at the same moment as somebody else
    assert await world.press("next", ann) == "" and "Try again" in await world.press("like", ann)
    assert station.control.await_count == before + 1


async def test_the_buttons_with_an_ordinary_link(world):
    ann = world.person()
    await world.do("play", ann, link=LINK)
    room = world.bot.rooms[1]
    for what in ("next", "previous", "like", "dislike"):
        assert "Copy for Discord" in await world.press(what, ann)
    assert await world.press("pause", ann) == "" and room.mixer.held  # only here
    assert await world.press("pause", ann) == "" and not room.mixer.held
    assert not room.station.control.await_count
    room.station.together, room.station.listeners = True, 3
    assert "voted" in await world.press("next", ann) and room.station.skip.await_count == 1


async def test_buttons_from_before_a_restart(world):
    assert "Nothing is playing" in await world.press("next", world.person())


async def test_one_panel_that_keeps_up(world):
    ann = world.person()
    await world.do("play", ann, link=LINK)
    first, room = world.last.channel.fetch_message.return_value, world.bot.rooms[1]
    assert room.message is first
    room.station.liked = True
    room.station.on_change()
    await asyncio.sleep(.01)
    view = first.edit.await_args.kwargs["view"]
    assert {b.custom_id: b.style for b in view.children}["feedback:like"] is discord.ButtonStyle.success
    await world.do("now", ann)
    assert first.delete.await_count == 1 and room.message is not first
    first.edit.reset_mock()
    room.message.edit.side_effect = discord.NotFound(MagicMock(status=404), "gone")
    await room.redraw()
    assert room.message is None and not first.edit.await_count
    await room.redraw()


async def test_saved_songs_when_listening_together(world):
    ann = world.person()
    await world.do("play", ann, link=LINK)
    assert "Listen together" in await world.do("add", ann, song="k1")
    station = world.bot.rooms[1].station
    station.together = True
    assert "in the queue" in await world.do("add", ann, song="slow elevator") and station.add.await_args.args == ("k1",)
    assert "no saved song" in await world.do("add", ann, song="Nope")
    assert "added by Ann" in await world.do("queue", ann)


async def test_leaves_when_everybody_has(world, monkeypatch):
    await world.do("play", world.person(), link=LINK)
    world.channel.members.clear()
    clock = [1000.]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    await world.bot._look_around.coro(world.bot)
    clock[0] += 60
    await world.bot._look_around.coro(world.bot)
    assert world.bot.rooms
    clock[0] += 70
    await world.bot._look_around.coro(world.bot)
    assert not world.bot.rooms


async def test_the_station_goes_off_the_air(world):
    await world.do("play", world.person(), link=LINK)
    world.bot.rooms[1].station.on_gone("The station went off the air.")
    await asyncio.sleep(.01)
    assert not world.bot.rooms and world.voice.disconnect.await_count == 1


def test_words_from_elsewhere_are_only_words():
    assert "@everyone" not in plain("@everyone") and "https://" not in plain("see https://evil.example") and plain("*a*") == "\\*a\\*"
    assert "None" not in answer({"state": "something new", "words": "", "seconds": 0})
    assert words_of(SONG) == "La la\n\nHey"
    s = Thing(song=SONG, paused=False, remote=False, talks=False, coming=SONG, hosts=["Rakim", "Luna"], queue=[])
    assert "@everyone" not in str(card(s).to_dict())


def test_it_asks_for_no_messages_and_mentions_nobody():
    b = Bot()
    assert not b.intents.message_content and not b.intents.guild_messages and not b.intents.members
    assert b.allowed_mentions.everyone is False and Room(b, None).mixer.volume == .6


async def test_in_the_hosts_app_play_finds_the_station_by_itself(world):
    ann = world.person()
    assert "Which station" in await world.do("play", ann)
    world.bot.own = AsyncMock(return_value="")
    assert "isn't live" in await world.do("play", ann) and not world.bot.rooms
    world.bot.own.return_value = f"{LINK}/#remote=abcdefghijklmnopqrstuvwx"
    await world.do("play", ann)
    assert world.bot.rooms[1].station.address == LINK and world.bot.rooms[1].station.code == "abcdefghijklmnopqrstuvwx"


async def test_play_wakes_a_paused_radio(world, monkeypatch):
    opened, remote = FakeStation.open, True

    async def asleep(self):
        await opened(self)
        self.paused, self.remote = True, remote
    monkeypatch.setattr(FakeStation, "open", asleep)
    ann = world.person()
    await world.do("play", ann, link=f"{LINK}/#remote=abcdefghijklmnopqrstuvwx")
    world.bot.rooms[1].station.control.assert_awaited_once_with("resume")
    await world.do("stop", ann)
    remote = False  # an ordinary link: it can't, so it says why it's quiet
    await world.do("play", ann, link=LINK)
    room = world.bot.rooms[1]
    assert not room.station.control.await_count and "radio is paused" in str(room.look()["embed"].to_dict())
