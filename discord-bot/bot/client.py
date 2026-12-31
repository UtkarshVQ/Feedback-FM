"""The bot itself: its commands, and one voice channel per server. It is always deafened, and nothing in it can hear."""

import asyncio
import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import tasks

from .links import station as address_of
from .sound import Mixer
from .station import NotThere, Song, Station

ALONE_S = 120
COLOUR = 0xFF4F8B
PERMISSIONS = discord.Permissions(view_channel=True, connect=True, speak=True, send_messages=True, embed_links=True)
ANSWERS = {
    "waiting": "Sent: **{words}**. I'll tell you if it gets picked.", "coming": "Picked: **{words}**. It comes on in a song or two.", "playing": "That's what's on already: **{words}**.",
    "no": "Not this time: **{words}**. Try another one.", "unclear": "That didn't sound like a music request. Try a genre, a mood, an instrument or something to sing about.",
    "wait": "One at a time for the whole channel. You can send another in {seconds}s.", "full": "There are enough requests waiting already. Try again in a bit.", "added": "**{words}** is in the queue.",
    "there": "**{words}** is in the queue already.", "on": "**{words}** is on right now.", "plenty": "This channel can have {words} songs waiting. Let one play first."}
log = logging.getLogger("feedback")


class Sorry(app_commands.AppCommandError):
    """Why not, in words for whoever asked."""


def plain(words: str) -> str:
    """Titles and requests come from elsewhere: they can't format, link or mention anything."""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(words)).replace("://", ":/\u200b/")


def answer(news: dict) -> str:
    return ANSWERS.get(news["state"], "Done.").format(words=plain(news["words"]) or "that", seconds=news["seconds"])


def clock(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02}"


def card(station: Station) -> discord.Embed:
    song = station.song
    e = discord.Embed(title=plain(song.title), description=f"{plain(song.genre)} · {song.bpm} BPM · {plain(song.key)} · {clock(song.seconds)}", colour=COLOUR)
    e.set_author(name="On a break" if station.paused else "On Feedback FM now")
    if station.coming:
        e.add_field(name="Next", value=plain(station.coming.title))
    if station.hosts:
        e.add_field(name="On air", value=plain(" and ".join(station.hosts)))
    e.set_footer(text="Ask for something with /request")
    return e


def words_of(song: Song) -> str:
    """The lyrics, without the notes to the singer."""
    lines = [line for line in song.lyrics.splitlines() if not re.fullmatch(r"\s*\[.*\]\s*", line)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class Sound(discord.AudioSource):
    def __init__(self, mixer: Mixer):
        self.mixer = mixer

    def read(self) -> bytes:
        return self.mixer.render()

    def is_opus(self) -> bool:
        return False


class Room:
    """A voice channel with a station playing in it."""

    def __init__(self, bot: "Bot", guild: discord.Guild):
        self.bot, self.guild = bot, guild
        self.mixer = Mixer()
        self.station: Station | None = None
        self.voice: discord.VoiceClient | None = None
        self.message: discord.Message | None = None  # shows what's on, and is kept up to date
        self.asker: discord.Interaction | None = None
        self.votes: tuple[str, set[int]] = ("", set())
        self.alone_since: float | None = None
        self.closed = False

    @property
    def people(self) -> list[discord.Member]:
        return [m for m in self.voice.channel.members if not m.bot] if self.voice and self.voice.channel else []

    async def tune(self, address: str) -> None:
        """Play this station from now on. The old one goes on if there's nothing there."""
        mixer = Mixer(self.mixer.volume)
        station = Station(address, mixer)
        await station.open()
        old, self.station, self.mixer = self.station, station, mixer
        station.on_song = self._changed
        station.on_news = self._news
        station.on_gone = lambda why: self.bot.later(self.close(why)) if self.station is station else None
        if self.voice and self.voice.is_playing():
            self.voice.source = Sound(mixer)
        if old:
            await old.close()
        if station.together:
            await station.introduce(re.sub(r"[^\w' .-]", "", self.guild.name)[:20].strip() or "Discord")

    async def join(self, channel: discord.VoiceChannel) -> None:
        self.voice = await channel.connect(self_deaf=True, timeout=30)
        self.voice.play(Sound(self.mixer), after=lambda e: self.bot.loop.call_soon_threadsafe(self._ended, e), application="audio", signal_type="music",
                        bitrate=max(64, min(128, channel.bitrate // 1000)))

    def _ended(self, error: Exception | None) -> None:
        if error:
            log.warning("The sound stopped: %s", error)
        if not self.closed:
            self.bot.later(self.close("I lost the connection to the voice channel. Use /play to bring me back."))

    def _changed(self) -> None:
        self.bot.later(self.bot.show_status())
        if self.message:
            self.bot.later(self._redraw())

    async def _redraw(self) -> None:
        try:
            self.message = await self.message.edit(embed=card(self.station))
        except discord.HTTPException:
            self.message = None  # deleted, or in a channel we can't write in

    def _news(self, news: dict) -> None:
        if self.asker and news["state"] in ("coming", "playing", "no"):
            self.bot.later(self._tell(self.asker, answer(news)))
            self.asker = None

    async def _tell(self, asker: discord.Interaction, words: str) -> None:
        if not asker.is_expired():
            await asker.followup.send(words)

    async def close(self, why: str = "") -> None:
        if self.closed:
            return
        self.closed = True
        if self.bot.rooms.get(self.guild.id) is self:
            del self.bot.rooms[self.guild.id]
        if self.station:
            await self.station.close()
        if self.voice:
            await self.voice.disconnect(force=True)
        if self.message:
            try:
                await self.message.edit(embed=discord.Embed(description=why or "That's it for now.", colour=COLOUR))
            except discord.HTTPException:
                pass
        await self.bot.show_status()


class Bot(discord.Client):
    def __init__(self):
        intents = discord.Intents.none()  # it sees who is in a voice channel, and no messages
        intents.guilds = intents.voice_states = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none(), activity=discord.CustomActivity("/play a station"))
        self.tree = app_commands.CommandTree(self, allowed_contexts=app_commands.AppCommandContext(guild=True, dm_channel=False, private_channel=False),
                                             allowed_installs=app_commands.AppInstallationType(guild=True, user=False))
        self.rooms: dict[int, Room] = {}
        self._busy: dict[int, asyncio.Lock] = {}
        self._later: set[asyncio.Task] = set()
        self._status = ""
        add_commands(self)

    def later(self, work) -> None:
        async def careful():
            try:
                await work
            except discord.HTTPException as e:
                log.info("Discord said no: %s", e)
        task = self.loop.create_task(careful())
        self._later.add(task)
        task.add_done_callback(self._later.discard)

    def lock(self, guild: discord.Guild) -> asyncio.Lock:
        return self._busy.setdefault(guild.id, asyncio.Lock())

    async def setup_hook(self) -> None:
        await self.tree.sync()
        self._look_around.start()

    async def on_ready(self) -> None:
        print(f"{self.user} is online, in {len(self.guilds)} server{'' if len(self.guilds) == 1 else 's'}.\n"
              f"To add it to one: {discord.utils.oauth_url(self.application_id, permissions=PERMISSIONS, scopes=('bot', 'applications.commands'))}", flush=True)

    async def show_status(self) -> None:
        """The song that's on, unless servers are listening to different ones."""
        songs = {r.station.song.title for r in self.rooms.values() if r.station and r.station.song and not r.station.paused}
        words = songs.pop() if len(songs) == 1 else "/play a station"
        if words != self._status:
            self._status = words
            await self.change_presence(activity=discord.CustomActivity(words[:120]))

    async def on_voice_state_update(self, member: discord.Member, before, after) -> None:
        if member.id == self.user.id and after.channel is None and (room := self.rooms.get(member.guild.id)) and room.voice and not self.lock(member.guild).locked():
            await asyncio.sleep(3)  # Discord reconnects by itself when it's only a hiccup
            if self.rooms.get(member.guild.id) is room and member.guild.me.voice is None:
                await room.close("Somebody took me out of the channel. Use /play to bring me back.")

    @tasks.loop(seconds=15)
    async def _look_around(self) -> None:
        for room in list(self.rooms.values()):
            if room.people or room.voice is None:
                room.alone_since = None
            elif room.alone_since is None:
                room.alone_since = time.monotonic()
            elif time.monotonic() - room.alone_since > ALONE_S:
                await room.close("Everybody left, so I did too.")

    async def close(self) -> None:
        for room in list(self.rooms.values()):
            await room.close("The bot was switched off.")
        await super().close()


def add_commands(bot: Bot) -> None:
    tree = bot.tree

    def room_of(i: discord.Interaction) -> Room:
        """The room, for people who are in it."""
        room = bot.rooms.get(i.guild_id)
        if room is None or room.station is None or room.voice is None:
            raise Sorry("Nothing is playing. Start with /play and a station's link.")
        if i.user not in room.people:
            raise Sorry(f"You can do that from {room.voice.channel.mention}, where it's playing.")
        return room

    @tree.command(description="Play a Feedback FM station in your voice channel")
    @app_commands.describe(link="The link its host shares: https://some-words.trycloudflare.com")
    async def play(i: discord.Interaction, link: app_commands.Range[str, 1, 300]):
        address = address_of(link)
        if address is None:
            raise Sorry("That isn't a link to a station. It looks like `https://some-words.trycloudflare.com`, and the host gets it from **Go live**.")
        channel = i.user.voice.channel if i.user.voice else None
        if not isinstance(channel, discord.VoiceChannel):
            raise Sorry("Join a voice channel first, then I'll come to you.")
        may = channel.permissions_for(i.guild.me)
        if not (may.view_channel and may.connect and may.speak):
            raise Sorry(f"I'm not allowed to join and speak in {channel.mention}. Somebody who runs this server can change that.")
        if bot.lock(i.guild).locked():
            raise Sorry("I'm already on my way.")
        async with bot.lock(i.guild):
            room = bot.rooms.get(i.guild_id)
            if room and room.voice and room.voice.channel != channel and room.people:
                raise Sorry(f"I'm playing for people in {room.voice.channel.mention}. Join them, or ask them to /stop.")
            await i.response.defer(thinking=True)
            if room and room.voice and room.voice.channel != channel:
                await room.close("I moved to another channel.")
                room = None
            fresh = room is None
            room = room or Room(bot, i.guild)
            try:
                await room.tune(address)
                if fresh:
                    bot.rooms[i.guild_id] = room
                    await room.join(channel)
            except NotThere as e:
                if fresh:
                    await room.close()
                raise Sorry(str(e)) from e
            except (discord.DiscordException, TimeoutError, OSError) as e:
                await room.close()
                log.warning("Couldn't join: %s", e)
                raise Sorry("I couldn't get into the voice channel. Try again in a moment.") from e
        sent = await i.followup.send(embed=card(room.station), wait=True)
        try:  # as an ordinary message it can be kept up to date for longer than the 15 minutes an answer lasts
            room.message = await i.channel.fetch_message(sent.id) if may_edit(i) else None
        except discord.HTTPException:
            room.message = None
        await bot.show_status()

    def may_edit(i: discord.Interaction) -> bool:
        return isinstance(i.channel, discord.abc.GuildChannel | discord.Thread) and i.app_permissions.view_channel and i.app_permissions.read_message_history

    @tree.command(description="Stop, and leave the voice channel")
    async def stop(i: discord.Interaction):
        room = bot.rooms.get(i.guild_id)
        if room and room.people:
            room = room_of(i)
        if room is None:
            raise Sorry("Nothing is playing.")
        await i.response.send_message("Bye for now.")
        await room.close()

    @tree.command(description="What's playing")
    async def now(i: discord.Interaction):
        room = bot.rooms.get(i.guild_id)
        if room is None or room.station is None:
            raise Sorry("Nothing is playing. Start with /play and a station's link.")
        e = card(room.station)
        if (at := room.mixer.heard(room.station.song.id)) is not None and at >= 0:
            e.description += f"\n{clock(min(at, room.station.song.seconds))} in"
        await i.response.send_message(embed=e, ephemeral=True)

    @tree.command(description="The words of the song that's playing")
    async def lyrics(i: discord.Interaction):
        song = room_of(i).station.song
        words = plain(words_of(song))
        await i.response.send_message(embed=discord.Embed(title=plain(song.title), description=words[:4000] or "This one is instrumental.", colour=COLOUR), ephemeral=True)

    @tree.command(description="Ask the station for something")
    @app_commands.describe(what="jazz, slower, more sax, a song about the sea")
    async def request(i: discord.Interaction, what: app_commands.Range[str, 2, 140]):
        room = room_of(i)
        await i.response.defer(thinking=True)
        news = await room.station.ask(what)
        if news["state"] == "waiting":
            room.asker = i
        await i.followup.send(answer(news))

    @tree.command(description="Vote to skip this song")
    async def skip(i: discord.Interaction):
        room = room_of(i)
        if not room.station.together:
            raise Sorry("On this station the host decides. With **Listen together** switched on, listeners can skip.")
        song = room.station.song.id
        if room.votes[0] != song:
            room.votes = (song, set())
        room.votes[1].add(i.user.id)
        have, need = len(room.votes[1] & {m.id for m in room.people}), len(room.people) // 2 + 1
        if have < need:
            await i.response.send_message(f"{have} of {need} votes to skip.")
            return
        sent = await room.station.skip()
        others = room.station.listeners > 1
        await i.response.send_message("I've lost the station for a moment. Try again in a bit." if not sent else "This channel votes to skip. It counts as one listener, so the others have a say too." if others else "Skipping.")

    @tree.command(description="What's coming up")
    async def queue(i: discord.Interaction):
        s = room_of(i).station
        rows = [(s.coming.title, "")] if s.coming else []
        rows += [q for q in s.queue if not rows or q[0] != rows[0][0]]
        words = "\n".join(f"{n}. {plain(title)}{f' · added by {plain(by)}' if by else ''}" for n, (title, by) in enumerate(rows[:15], 1))
        await i.response.send_message(embed=discord.Embed(title="Coming up", description=words or "The next one is being made.", colour=COLOUR), ephemeral=True)

    @tree.command(description="Add one of the host's saved songs to the queue")
    @app_commands.describe(song="Start typing its title")
    async def add(i: discord.Interaction, song: app_commands.Range[str, 1, 100]):
        room = room_of(i)
        if not room.station.together:
            raise Sorry("That works when the host has **Listen together** switched on. On a station you can still /request something.")
        key = next((k for k, title in room.station.songs if song == k or song.lower() == title.lower()), None)
        if key is None:
            raise Sorry("There's no saved song by that name. Pick one from the list, or /request something new.")
        await i.response.defer(thinking=True)
        await i.followup.send(answer(await room.station.add(key)))

    @add.autocomplete("song")
    async def titles(i: discord.Interaction, typed: str):
        room = bot.rooms.get(i.guild_id)
        found = [(k, t) for k, t in room.station.songs if typed.lower() in t.lower()] if room and room.station and i.user in room.people else []
        return [app_commands.Choice(name=t, value=k) for k, t in found[:25]]

    @tree.command(description="How loud the station is for everyone. You can also right-click the bot for yourself")
    @app_commands.describe(percent="From 1 to 100. It starts at 60")
    async def volume(i: discord.Interaction, percent: app_commands.Range[int, 1, 100]):
        room_of(i).mixer.volume = percent / 100
        await i.response.send_message(f"Volume: {percent}%")

    @tree.error
    async def trouble(i: discord.Interaction, error: app_commands.AppCommandError):
        cause = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        if not isinstance(cause, (Sorry, NotThere)):
            log.error("/%s went wrong", i.command.name if i.command else "?", exc_info=cause)
        words = str(cause) if isinstance(cause, (Sorry, NotThere)) else "That went wrong on my side. Try again in a moment."
        try:
            await (i.followup.send(words, ephemeral=True) if i.response.is_done() else i.response.send_message(words, ephemeral=True))
        except discord.HTTPException:
            pass
