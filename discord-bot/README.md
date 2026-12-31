# Feedback FM for Discord

A bot that plays a [Feedback FM](..) station in a voice channel. The host goes live and shares the link; somebody types `/play` with it, and everyone in the channel hears the songs and the RJs, crossfades and all, at the same moment as the host.

It only plays. It joins deafened, asks Discord for no messages, and has no code that listens. What people want goes in as a typed `/request`.

## Commands

| | |
|---|---|
| `/play link` | plays that station in the voice channel you're in. With another link, it changes over |
| `/stop` | leaves. It also leaves by itself two minutes after everybody else has |
| `/now`, `/lyrics`, `/queue` | what's on, its words, and what's coming up. Only you see the answer |
| `/request what` | "jazz", "slower, more sax", "a song about the sea". The host's radio decides, and the bot says what became of it |
| `/skip` | a vote: more than half of the channel. Only while the host has **Listen together** on |
| `/add song` | adds one of the host's saved songs to the queue. Also only with **Listen together** |
| `/volume` | for everyone. For yourself, right-click the bot |

`/request`, `/skip`, `/add`, `/volume` and `/stop` are for people in the channel where it's playing.

## Setting it up

Somebody has to run the bot, on any Windows computer that is on while people listen. It doesn't have to be the host's, and it needs no graphics card. Each server can play a different station.

1. Open the [Discord Developer Portal](https://discord.com/developers/applications), choose **New Application** and give it a name.
2. On the **Installation** page, set the install link to **None**. On the **Bot** page, switch **Public Bot** off, so only you can add it to servers. Leave the three intents off: it doesn't need them.
3. Still on the **Bot** page, press **Reset Token** and copy it. It is the bot's password, so don't share it.
4. Get [uv](https://docs.astral.sh/uv/getting-started/installation/), then double-click `start.bat` and paste the token. It is kept in `.env`, on this computer only.
5. Open the link that the window shows, and choose your server.

Then join a voice channel and type `/play`. Close the window to switch the bot off.

On Linux or a Mac: install `libopus`, then `uv sync --no-dev` and `.venv/bin/python -m bot`. That hasn't been tried.

## Good to know

- **The host's link changes** every time they go live, so the bot needs the new one each time.
- **Private and group calls** aren't possible: Discord only lets bots into servers' voice channels. A server with just your friends does the same. Stage channels aren't supported either.
- **The bot counts as one listener.** Its requests come from the channel as a whole, one every 20 seconds, and it has one vote in a skip. A station takes up to 8 bots or browsers from one address.
- **The link is as private as you make it.** People see that you used `/play`, and the bot never posts the link itself.
- If a command doesn't show up, restart Discord with Ctrl+R.

## How it works

```
the host's radio  ──link──>  station.py ──>  sound.py  ──>  client.py  ──>  Discord
                             listens along   mixes it       the commands
```

The bot is a listener like any browser: it opens the link, and hears which song starts when. `sound.py` does what `web/player.js` does on the page, 20 milliseconds at a time. If one of them changes, the other probably should too.

Anyone in a server can type a link, so `links.py` only lets stations through: a name under `trycloudflare.com`, never an address inside your network. A station can't send the bot anywhere else, and what it says is checked for size and sense.

```
uv sync
.venv\Scripts\python -m pytest
```

[MIT](../LICENSE), like the rest. Built on discord.py (MIT).
