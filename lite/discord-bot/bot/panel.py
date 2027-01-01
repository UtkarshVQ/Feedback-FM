"""What's on, as a card with buttons underneath, like the player at the bottom of the radio's own page."""

import math
import re
from pathlib import Path

import discord

from .station import Song, Station

ART = Path(__file__).resolve().parent.parent / "art"
ICONS = ("fm_previous", "fm_play", "fm_pause", "fm_next", "fm_stop", "fm_like", "fm_dislike")
SPARE = {"fm_previous": "Back", "fm_play": "Play", "fm_pause": "Pause", "fm_next": "Next", "fm_stop": "Stop", "fm_like": "Like", "fm_dislike": "Not for me"}  # if Discord won't take the icons
BAR = 18
# The first colour each genre wears on the radio's page (web/colours.js), as a hue
HUES = {"for you": 355, "pop": 350, "chill rap": 35, "trap": 305, "drum and bass": 225, "heavy drum and bass": 145, "rock": 25, "indie rock": 175, "pop punk": 345, "metal": 20, "edm": 250, "deep house": 285,
        "french house": 320, "techno": 165, "uk garage": 150, "synthwave": 330, "funk": 340, "disco": 325, "r&b": 10, "soul": 40, "afrobeats": 150, "reggaeton": 18, "reggae": 148, "country": 50, "acoustic folk": 140,
        "blues": 255, "jazz": 262, "bossa nova": 170, "lo-fi hip hop": 295, "ambient": 210, "cinematic orchestral": 270, "polka": 25}


def colour(genre: str) -> discord.Colour:
    """The hue as light: oklch(.7 .2 h), the way the page writes it."""
    first = genre.split(" + ")[0].lower()
    h = math.radians(HUES.get(first, sum(map(ord, first)) * 31 % 360))
    a, b = .2 * math.cos(h), .2 * math.sin(h)
    lms = [(.7 + x * a + y * b) ** 3 for x, y in ((.3963377774, .2158037573), (-.1055613458, -.0638541728), (-.0894841775, -1.2914855480))]
    rgb = [sum(k * v for k, v in zip(row, lms, strict=True)) for row in ((4.0767416621, -3.3077115913, .2309699292), (-1.2684380046, 2.6097574011, -.3413193965), (-.0041960863, -.7034186147, 1.7076147010))]
    return discord.Colour.from_rgb(*(round(255 * (1.055 * min(1, max(0, v)) ** (1 / 2.4) - .055 if v > .0031308 else 12.92 * max(0, v))) for v in rgb))


def plain(words: str) -> str:
    """Titles and requests come from elsewhere: they can't format, link or mention anything."""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(words)).replace("://", ":/\u200b/")


def clock(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02}"


def words_of(song: Song) -> str:
    """The lyrics, without the notes to the singer."""
    lines = [line for line in song.lyrics.splitlines() if not re.fullmatch(r"\s*\[.*\]\s*", line)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def card(station: Station, at: float | None = None, held: bool = False, last: str = "") -> discord.Embed:
    song = station.song
    at = min(max(0., at or 0.), song.seconds)
    spot = min(BAR - 1, int(at / max(1., song.seconds) * BAR))
    e = discord.Embed(title=plain(song.title), colour=colour(song.genre),
                      description=f"{plain(song.genre.capitalize())} · {song.bpm} BPM · {plain(song.key)}\n\n`{clock(at)}` {'━' * spot}●{'─' * (BAR - 1 - spot)} `{clock(song.seconds)}`")
    e.set_author(name="Paused" if station.paused else "Paused in this channel" if held else "On Feedback FM now")
    if station.coming or station.queue:
        e.add_field(name="Next", value=plain(station.coming.title if station.coming else station.queue[0][0]))
    if station.hosts:
        e.add_field(name="On air", value=plain(" and ".join(station.hosts)))
    if station.paused:
        e.add_field(name="Why it's quiet", value="The host's radio is paused, and that pauses it here too." + (" Press play to go on." if station.remote else ""), inline=False)
    e.set_footer(text=last or ("Talk to the RJ with the button, or /request" if station.talks else "Ask for something with Request, or /request"))
    return e


class Panel(discord.ui.View):
    """The buttons. They keep their names, so the ones under an old message still work after the bot was away."""

    def __init__(self, press, icons: dict[str, discord.Emoji], paused: bool = False, liked: bool | None = None, talks: bool = False):
        super().__init__(timeout=None)
        grey, S = discord.ButtonStyle.secondary, discord.ButtonStyle

        def add(what: str, style=grey, row: int = 0, icon: str = "", label: str = "") -> None:
            button = discord.ui.Button(style=style, row=row, custom_id=f"feedback:{what}", emoji=icons.get(icon), label=label or (None if icon in icons else SPARE[icon]))

            async def pressed(i: discord.Interaction) -> None:
                await press(i, what)
            button.callback = pressed
            self.add_item(button)
        add("previous", icon="fm_previous")
        add("pause", S.primary, icon="fm_play" if paused else "fm_pause")
        add("next", icon="fm_next")
        add("stop", icon="fm_stop")
        add("dislike", S.danger if liked is False else grey, 1, "fm_dislike")
        add("like", S.success if liked else grey, 1, "fm_like")
        add("request", row=1, label="Talk to the RJ" if talks else "Request")
        add("lyrics", row=1, label="Lyrics")


class Ask(discord.ui.Modal):
    """With the host's link for Discord it's the same box as on their page. With an ordinary one, a request for the host to pick from."""

    def __init__(self, send, talks: bool = False):
        super().__init__(title="Talk to the RJ" if talks else "Ask the station for something")
        self._send = send
        self.what = discord.ui.TextInput(label="Ask for anything" if talks else "What would you like to hear?", min_length=2, max_length=500 if talks else 140, style=discord.TextStyle.paragraph if talks else discord.TextStyle.short,
                                         placeholder="Slower, more sax, English lyrics from now on, a song about my cat" if talks else "jazz, slower, more sax, a song about the sea")
        self.add_item(self.what)

    async def on_submit(self, i: discord.Interaction) -> None:
        await self._send(i, str(self.what))
