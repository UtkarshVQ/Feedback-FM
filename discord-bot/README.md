# Feedback FM for Discord

<img src="art/icon.gif" width="96" align="right" alt="">

A bot that plays a [Feedback FM](..) station in a voice channel. The host goes live and shares the link; somebody types `/play` with it, and everyone in the channel hears the songs and the RJs, crossfades and all, at the same moment as the host.

It only plays. It joins deafened, asks Discord for no messages, and has no code that listens. What people want goes in as a typed `/request`.

## The player

After `/play`, the song that's on shows up as a card with buttons, and it keeps up with the radio:

- **Previous, pause, next and stop**
- **Thumbs down and up**, the same as on the radio: they teach it what to play more of, and a thumbs down skips the song. Press again to take a thumb back
- **Talk to the RJ**, the same box as in the app: "slower, more sax", "English lyrics from now on", or just a chat. The RJ answers in the channel, and out loud on the radio. With the ordinary link it is **Request** instead, and the host's radio picks
- **Lyrics**, which only you see

Everyone on the server can use them, also from outside the voice channel. Only stop and requests are for people who are listening.

**If the host pauses the radio, it's paused on Discord too.** To silence only their own computer, the host mutes it with the speaker icon. With the link from **Copy for Discord**, `/play` starts a paused radio again.

**The host decides whether the buttons work.** In Feedback FM 1.1 or later, **Go live** has two links. The one from **Copy for Discord** gives the server those controls over the host's own radio, for everybody who listens to it. With the ordinary link the bot only listens: pause makes it silent in this channel, and next is a vote if the host has **Listen together** on.

## Commands

| | |
|---|---|
| `/play link` | plays that station in the voice channel you're in. With another link, it changes over |
| `/stop` | leaves. It also leaves by itself two minutes after everybody else has |
| `/now` | brings the player back to the bottom of the chat |
| `/lyrics`, `/queue` | the words, and what's coming up. Only you see the answer |
| `/request what` | the same as **Talk to the RJ**, or as **Request** with the ordinary link |
| `/skip` | the same as the next button |
| `/add song` | adds one of the host's saved songs to the queue. Only while the host has **Listen together** on |
| `/volume` | for everyone. For yourself, right-click the bot |

`/request`, `/add`, `/volume` and `/stop` are for people in the channel where it's playing.

## Setting it up

**The easy way is in the app**, version 1.1.1 or later: the Discord icon on the first page guides you through it and runs the bot for as long as the app is open. There, `/play` finds the station by itself. Don't run both with the same token, or every command is answered twice.

Without the app, for instance on another computer:

Somebody has to run the bot, on any Windows computer that is on while people listen. It doesn't have to be the host's, and it needs no graphics card. Each server can play a different station.

1. Open the [Discord Developer Portal](https://discord.com/developers/applications), choose **New Application** and give it a name.
2. On the **Installation** page, set the install link to **None**. On the **Bot** page, switch **Public Bot** off, so only you can add it to servers. Leave the three intents off: it doesn't need them.
3. Still on the **Bot** page, press **Reset Token** and copy it. It is the bot's password, so don't share it.
4. Get [uv](https://docs.astral.sh/uv/getting-started/installation/), then double-click `start.bat` and paste the token. It is kept in `.env`, on this computer only.
5. Open the link that the window shows, and choose your server.

The bot gives itself its picture and button icons the first time it starts. If the picture didn't work, upload [art/icon.gif](art/icon.gif) on the **Bot** page. Where Discord refuses a GIF, such as the **App Icon** on the **General Information** page, use [art/icon.png](art/icon.png).

Then join a voice channel and type `/play`. Close the window to switch the bot off.

On Linux or a Mac: install `libopus`, then `uv sync --no-dev` and `.venv/bin/python -m bot`. That hasn't been tried.

## Good to know

- **The host's link changes** every time they go live, so the bot needs the new one each time.
- **Private and group calls** aren't possible: Discord only lets bots into servers' voice channels. A server with just your friends does the same. Stage channels aren't supported either.
- **The bot counts as one listener.** With the ordinary link its requests come from the channel as a whole, one every 20 seconds, and it has one vote in a skip. A station takes up to 8 bots or browsers from one address.
- **Others on the server may be able to see the link** you typed after `/play`. The one for Discord hands out the controls until the host stops, so use it where you trust people. If somebody makes a mess, stop and go live again: the old one no longer works.
- If a command doesn't show up, restart Discord with Ctrl+R.

## How it works

```
the host's radio  ──link──>  station.py ──>  sound.py  ──>  client.py  ──>  Discord
                             listens along   mixes it       commands, and panel.py's buttons
```

The bot is a listener like any browser: it opens the link, and hears which song starts when. `sound.py` does what `web/player.js` does on the page, 20 milliseconds at a time. If one of them changes, the other probably should too.

Anyone in a server can type a link, so `links.py` only lets stations through: a name under `trycloudflare.com`, never an address inside your network. A station can't send the bot anywhere else, and what it says is checked for size and sense.

```
uv sync
.venv\Scripts\python -m pytest
```

[MIT](../LICENSE), like the rest. Built on discord.py (MIT).
