"""The bot itself: its commands and buttons, and one voice channel per server. It is always deafened, and nothing in it can hear."""

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable

import discord
from discord import app_commands
from discord.ext import tasks

from .links import code as code_in
from .links import station as address_of
from .panel import ART, ICONS, Ask, Panel, card, colour, plain, words_of
from .sound import Mixer
from .station import NotThere, Station

ALONE_S = 120
BETWEEN_S = 1.  # presses closer together than this count as one: two people had the same idea
REDRAW_S = 10
COLOUR = 0xFF4F8B
PERMISSIONS = discord.Permissions(view_channel=True, connect=True, speak=True, send_messages=True, embed_links=True, read_message_history=True, use_external_emojis=True)
ANSWERS = {
    "waiting": "Sent: **{words}**. I'll tell you if it gets picked.", "coming": "Picked: **{words}**. It comes on in a song or two.", "playing": "That's what's on already: **{words}**.",
    "no": "Not this time: **{words}**. Try another one.", "unclear": "That didn't sound like a music request. Try a genre, a mood, an instrument or something to sing about.",
    "wait": "One at a time for the whole server. You can send another in {seconds}s.", "full": "There are enough requests waiting already. Try again in a bit.", "added": "**{words}** is in the queue.",
    "there": "**{words}** is in the queue already.", "on": "**{words}** is on right now.", "busy": "Let the RJ catch up first. Try again in half a minute.", "trouble": "That went wrong at the station. Try again in a moment.", "plenty": "This server can have {words} songs waiting. Let one play first."}
DID = {"next": "Skipped by", "previous": "Put back on by", "pause": "Paused by", "resume": "Started again by", "like": "Liked by", "dislike": "Not for", "unlike": "Thumb taken back by"}
NO_REMOTE = "That changes the host's radio, so it needs their link for Discord: in Feedback FM, **Go live**, then **Copy for Discord**. Paste that one after /play."
NOTHING = "Nothing is playing. Start with /play and a station's link."
LOST = "I've lost the station for a moment. Try again in a bit."
log = logging.getLogger("feedback")


class Sorry(app_commands.AppCommandError):
    """Why not, in words for whoever asked."""


def answer(news: dict) -> str:
    return ANSWERS.get(news["state"], "Done.").format(words=plain(news["words"]) or "that", seconds=news["seconds"])


def told(who: str, words: str, news: dict) -> str:
    """A message to the RJ and what came of it, for everybody in the channel to read."""
    out = [f"**{plain(who[:40])}:** {plain(words)}", *(f"**{plain(host or 'RJ')}:** {plain(line)}" for host, line in news["lines"])]
    small = [*news["changes"], *([news["when"]] if news["changes"] and news["when"] else [])] + [n for n in news["notes"] if not any(n in line for _, line in news["lines"])]
    if small or not news["lines"]:
        out.append(f"-# {plain(' · '.join(small) or 'Nothing changed.')}")
    return "\n".join(out)[:1950]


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
        self.message: discord.Message | None = None  # the panel, kept up to date
        self.asker: discord.Interaction | None = None
        self.last, self._pressed = "", (float("-inf"), "")
        self.alone_since: float | None = None
        self.closed = self.checked = False
        self._drawing = asyncio.Lock()

    @property
    def people(self) -> list[discord.Member]:
        return [m for m in self.voice.channel.members if not m.bot] if self.voice and self.voice.channel else []

    async def tune(self, address: str, code: str = "") -> None:
        """Play this station from now on. The old one goes on if there's nothing there."""
        mixer = Mixer(self.mixer.volume)
        station = Station(address, mixer, code)
        await station.open()
        old, self.station, self.mixer, self.last = self.station, station, mixer, ""
        station.on_change = self._changed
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

    async def wake(self) -> None:
        """Somebody wants to hear it, so a paused radio goes on. Without the host's remote it stays paused, and the panel says so."""
        for _ in range(30):  # the remote is confirmed a moment after the first news
            if self.station.remote or not self.station.paused:
                break
            await asyncio.sleep(.1)
        if self.station.paused and self.station.remote:
            await self.station.control("resume")

    def check(self) -> None:
        """Once, a little after joining: what really goes out. When nobody hears it, the log says where to look."""
        self.checked = True
        link = getattr(self.voice, "_connection", None)
        log.info("Sending sound: loudest %.2f, %s, encrypted for the call: %s", self.mixer.loudest, "paused" if self.station and self.station.paused else "playing", getattr(link, "can_encrypt", "unknown"))

    def _ended(self, error: Exception | None) -> None:
        if error:
            log.warning("The sound stopped: %s", error)
        if not self.closed:
            self.bot.later(self.close("I lost the connection to the voice channel. Use /play to bring me back."))

    # ---- the panel ----

    def look(self) -> dict:
        s = self.station
        return {"embed": card(s, self.mixer.heard(s.song.id), self.mixer.held, self.last), "view": Panel(self.bot.press, self.bot.icons, s.paused or self.mixer.held, s.liked, s.talks)}

    async def show_in(self, i: discord.Interaction) -> None:
        """A new panel as the answer to somebody's command. The old one goes, so there is only ever one."""
        old = self.message
        sent = await i.followup.send(**self.look(), wait=True)
        self.message = None
        if i.app_permissions.view_channel and i.app_permissions.read_message_history:
            try:  # as an ordinary message it can be kept up to date for longer than the 15 minutes an answer lasts
                self.message = await i.channel.fetch_message(sent.id)
            except discord.HTTPException:
                pass
        if old:
            try:
                await old.delete()
            except discord.HTTPException:
                pass

    def _changed(self) -> None:
        self.bot.later(self.bot.show_status())
        self.bot.later(self.redraw())

    async def redraw(self) -> None:
        async with self._drawing:
            if self.message and self.station and not self.closed:
                try:
                    await self.message.edit(**self.look())
                except (discord.NotFound, discord.Forbidden):
                    self.message = None  # deleted, or in a channel we can't write in
                except discord.HTTPException:
                    pass  # next time

    async def press(self, who: str, what: str) -> str:
        """One of the host's controls. What to tell whoever pressed it, or nothing if it simply happened."""
        s, pressed = self.station, what
        if what == "pause" and (self.mixer.held or not s.remote):  # without the remote, only this channel goes quiet
            self.mixer.held = not self.mixer.held
            what = "pause" if self.mixer.held else "resume"
        elif time.monotonic() - self._pressed[0] < BETWEEN_S:
            return "" if self._pressed[1] == what else "Somebody pressed a button at the same moment. Try again."
        elif s.remote:
            what = "resume" if what == "pause" and s.paused else "unlike" if (what, s.liked) in (("like", True), ("dislike", False)) else what
            if not await s.control(what):
                return LOST
            self._pressed = time.monotonic(), pressed
        elif what == "next" and s.together:
            if not await s.skip():
                return LOST
            self._pressed = time.monotonic(), pressed
            if s.listeners > 1:
                return "The bot has voted to skip. It counts as one listener, so the others have a say too. With the host's link from **Copy for Discord**, it can skip right away."
        else:
            return NO_REMOTE
        self.last = f"{DID[what]} {who[:40]}"
        self._changed()
        return ""

    # ---- requests ----

    async def request(self, i: discord.Interaction, wish: str) -> None:
        await i.response.defer(thinking=True)
        if self.station.talks:
            news = await self.station.say(wish, i.user.display_name)
            await i.followup.send(told(i.user.display_name, wish, news) if news["state"] == "said" else answer(news))
            return
        news = await self.station.ask(wish)
        if news["state"] == "waiting":
            self.asker = i
        await i.followup.send(answer(news))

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
        async with self._drawing:
            if self.message:
                try:
                    await self.message.edit(embed=discord.Embed(description=why or "That's it for now.", colour=COLOUR), view=None)
                except discord.HTTPException:
                    pass
        await self.bot.show_status()


class Bot(discord.Client):
    """`own` finds the station of whoever runs the bot, and `tell` hears how it's doing: both are for the app, which the bot can be a part of."""

    def __init__(self, own: Callable[[], Awaitable[str]] | None = None, tell: Callable[[dict], None] = lambda about: None):
        intents = discord.Intents.none()  # it sees who is in a voice channel, and no messages
        intents.guilds = intents.voice_states = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none(), activity=discord.CustomActivity("/play a station"))
        self.tree = app_commands.CommandTree(self, allowed_contexts=app_commands.AppCommandContext(guild=True, dm_channel=False, private_channel=False),
                                             allowed_installs=app_commands.AppInstallationType(guild=True, user=False))
        self.rooms: dict[int, Room] = {}
        self.icons: dict[str, discord.Emoji] = {}
        self._busy: dict[int, asyncio.Lock] = {}
        self._later: set[asyncio.Task] = set()
        self._status = ""
        self.own, self._tell = own, tell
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
        await self._dress()
        self.add_view(Panel(self.press, self.icons))  # for the buttons under messages from before
        await self.tree.sync()
        self._look_around.start()
        self._move_on.start()

    async def _dress(self) -> None:
        """The first time: give Discord the button icons and, unless it has a picture already, the bot's own."""
        try:
            self.icons = {e.name: e for e in await self.fetch_application_emojis() if e.name in ICONS}
            for name in ICONS:
                if name not in self.icons:
                    self.icons[name] = await self.create_application_emoji(name=name, image=(ART / f"{name}.png").read_bytes())
        except (discord.HTTPException, OSError) as e:
            log.warning("The buttons have words instead of icons: %s", e)
        if self.user.avatar is None:
            try:
                await self.user.edit(avatar=(ART / "icon.gif").read_bytes())
            except (discord.HTTPException, OSError) as e:
                log.warning("Couldn't set the bot's picture. You can upload art/icon.gif yourself on the Bot page: %s", e)

    async def on_ready(self) -> None:
        print(f"{self.user} is online, in {len(self.guilds)} server{'' if len(self.guilds) == 1 else 's'}.\nTo add it to one: {self.invitation}", flush=True)
        self.report()

    @property
    def invitation(self) -> str:
        return discord.utils.oauth_url(self.application_id, permissions=PERMISSIONS, scopes=("bot", "applications.commands"))

    def report(self) -> None:
        if self.is_ready():
            self._tell({"name": self.user.name, "link": self.invitation, "servers": sorted(g.name for g in self.guilds), "playing": [f"{r.voice.channel.name}, {r.guild.name}" for r in self.rooms.values() if r.voice and r.voice.channel]})

    async def on_guild_join(self, guild: discord.Guild) -> None:
        self.report()

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        self.report()

    async def show_status(self) -> None:
        """The song that's on, unless servers are listening to different ones."""
        self.report()
        songs = {r.station.song.title for r in self.rooms.values() if r.station and r.station.song and not r.station.paused}
        words = songs.pop() if len(songs) == 1 else "/play a station"
        if words != self._status:
            self._status = words
            await self.change_presence(activity=discord.CustomActivity(words[:120]))

    async def press(self, i: discord.Interaction, what: str) -> None:
        """A button under the panel. Anyone on the server can use them, except that only people who listen can send it away or ask for songs."""
        try:
            room = self.rooms.get(i.guild_id)
            if room is None or room.station is None:
                raise Sorry(NOTHING)
            if what == "lyrics":
                await i.response.send_message(embed=lyrics_of(room), ephemeral=True)
            elif what == "request":
                await i.response.send_modal(Ask(self.wish, self.inside(i).station.talks))
            elif what == "stop":
                await self.send_away(i)
            else:
                await i.response.defer()
                if words := await room.press(i.user.display_name, what):
                    await i.followup.send(words, ephemeral=True)
        except Exception as e:
            await self.explain(i, e, what)

    async def wish(self, i: discord.Interaction, words: str) -> None:
        try:
            await self.inside(i).request(i, words)
        except Exception as e:
            await self.explain(i, e, "request")

    def inside(self, i: discord.Interaction) -> Room:
        """The room, for people who are in it."""
        room = self.rooms.get(i.guild_id)
        if room is None or room.station is None or room.voice is None:
            raise Sorry(NOTHING)
        if i.user not in room.people:
            raise Sorry(f"You can do that from {room.voice.channel.mention}, where it's playing.")
        return room

    async def send_away(self, i: discord.Interaction) -> None:
        room = self.rooms.get(i.guild_id)
        if room is None:
            raise Sorry("Nothing is playing.")
        if room.people:
            self.inside(i)
        await i.response.send_message(f"Stopped by {plain(i.user.display_name)}.")
        await room.close()

    async def explain(self, i: discord.Interaction, error: Exception, what: str) -> None:
        known = isinstance(error, (Sorry, NotThere))
        if not known:
            log.error("%s went wrong", what, exc_info=error)
        words = str(error) if known else "That went wrong on my side. Try again in a moment."
        try:
            await (i.followup.send(words, ephemeral=True) if i.response.is_done() else i.response.send_message(words, ephemeral=True))
        except discord.HTTPException:
            pass

    async def on_voice_state_update(self, member: discord.Member, before, after) -> None:
        if member.id == self.user.id and after.channel is None and (room := self.rooms.get(member.guild.id)) and room.voice and not self.lock(member.guild).locked():
            await asyncio.sleep(3)  # Discord reconnects by itself when it's only a hiccup
            if self.rooms.get(member.guild.id) is room and member.guild.me.voice is None:
                await room.close("Somebody took me out of the channel. Use /play to bring me back.")

    @tasks.loop(seconds=15)
    async def _look_around(self) -> None:
        for room in list(self.rooms.values()):
            if room.voice and not room.checked and room.mixer.loudest:
                room.check()
            if room.people or room.voice is None:
                room.alone_since = None
            elif room.alone_since is None:
                room.alone_since = time.monotonic()
            elif time.monotonic() - room.alone_since > ALONE_S:
                await room.close("Everybody left, so I did too.")

    @tasks.loop(seconds=REDRAW_S)
    async def _move_on(self) -> None:
        """The line that shows how far the song is."""
        for room in list(self.rooms.values()):
            if room.station and not room.station.paused and not room.mixer.held and room.people:
                self.later(room.redraw())

    async def close(self) -> None:
        for room in list(self.rooms.values()):
            await room.close("The bot was switched off.")
        await super().close()


def lyrics_of(room: Room) -> discord.Embed:
    song = room.station.song
    return discord.Embed(title=plain(song.title), description=plain(words_of(song))[:4000] or "This one is instrumental.", colour=colour(song.genre))


def add_commands(bot: Bot) -> None:
    tree = bot.tree

    def playing(i: discord.Interaction) -> Room:
        room = bot.rooms.get(i.guild_id)
        if room is None or room.station is None:
            raise Sorry(NOTHING)
        return room

    @tree.command(description="Play a Feedback FM station in your voice channel")
    @app_commands.describe(link="From the host's Go live panel: Copy for Discord. Leave it out if the bot runs in the host's own app")
    async def play(i: discord.Interaction, link: app_commands.Range[str, 1, 300] = ""):
        if not link and not bot.own:
            raise Sorry("Which station? Paste the host's link after /play. In Feedback FM it's under **Go live**, **Copy for Discord**.")
        if not link and not (link := await bot.own()):
            raise Sorry("The station isn't live. Whoever runs it presses **Go live** in Feedback FM, and then /play finds it.")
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
                raise Sorry(f"I'm playing for people in {room.voice.channel.mention}. Join them, or ask them to stop.")
            await i.response.defer(thinking=True)
            if room and room.voice and room.voice.channel != channel:
                await room.close("I moved to another channel.")
                room = None
            fresh = room is None
            room = room or Room(bot, i.guild)
            try:
                await room.tune(address, code_in(link))
                if fresh:
                    bot.rooms[i.guild_id] = room
                    await room.join(channel)
                await room.wake()
                log.info("Playing in a voice channel%s", ", but the radio is paused" if room.station.paused and not room.station.remote else "")
            except NotThere as e:
                if fresh:
                    await room.close()
                raise Sorry(str(e)) from e
            except (discord.DiscordException, TimeoutError, OSError) as e:
                await room.close()
                log.warning("Couldn't join: %s", e)
                raise Sorry("I couldn't get into the voice channel. Try again in a moment.") from e
        await room.show_in(i)
        await bot.show_status()

    @tree.command(description="Stop, and leave the voice channel")
    async def stop(i: discord.Interaction):
        await bot.send_away(i)

    @tree.command(description="What's playing, with the buttons. Brings them back to the bottom of the chat")
    async def now(i: discord.Interaction):
        room = playing(i)
        await i.response.defer(thinking=True)
        await room.show_in(i)

    @tree.command(description="Skip this song")
    async def skip(i: discord.Interaction):
        room = playing(i)
        await i.response.defer(thinking=True)
        await i.followup.send(await room.press(i.user.display_name, "next") or f"Skipped by {plain(i.user.display_name)}.")

    @tree.command(description="The words of the song that's playing")
    async def lyrics(i: discord.Interaction):
        await i.response.send_message(embed=lyrics_of(playing(i)), ephemeral=True)

    @tree.command(description="Talk to the RJ: ask for songs, or change how the station sounds")
    @app_commands.describe(what="jazz, slower, English lyrics from now on, a song about the sea")
    async def request(i: discord.Interaction, what: app_commands.Range[str, 2, 500]):
        await bot.inside(i).request(i, what)

    @tree.command(description="What's coming up")
    async def queue(i: discord.Interaction):
        s = playing(i).station
        rows = [(s.coming.title, "")] if s.coming else []
        rows += [q for q in s.queue if not rows or q[0] != rows[0][0]]
        words = "\n".join(f"{n}. {plain(title)}{f' · added by {plain(by)}' if by else ''}" for n, (title, by) in enumerate(rows[:15], 1))
        await i.response.send_message(embed=discord.Embed(title="Coming up", description=words or "The next one is being made.", colour=colour(s.song.genre)), ephemeral=True)

    @tree.command(description="Add one of the host's saved songs to the queue")
    @app_commands.describe(song="Start typing its title")
    async def add(i: discord.Interaction, song: app_commands.Range[str, 1, 100]):
        room = bot.inside(i)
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
        bot.inside(i).mixer.volume = percent / 100
        await i.response.send_message(f"Volume: {percent}%")

    @tree.error
    async def trouble(i: discord.Interaction, error: app_commands.AppCommandError):
        await bot.explain(i, error.original if isinstance(error, app_commands.CommandInvokeError) else error, f"/{i.command.name if i.command else '?'}")
