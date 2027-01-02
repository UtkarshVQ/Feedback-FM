# Feedback FM Lite

Feedback FM for laptops: a Windows app with the nonstop AI radio with a host you can talk to, meant for graphics cards with 4GB of memory, such as the laptop RTX 3050 Ti. It is complete in itself. Nothing here reads or changes [the full radio](..), and both can be installed on one PC.

![The radio in a browser: lyrics on a stage that takes its colours from the music, the RJ, the genre mixer and the queue](docs/screenshot.png)

On an RTX 3060 Ti it uses about 2GB of graphics memory and makes a two-minute song in about 20 seconds, plus about 40 on the processor to find the singer and time the lyrics. On a laptop RTX 3050 Ti a song of a bit over two minutes took 91 seconds, or 64 with the quick model, so it stays ahead of what plays. If the laptop runs hot, choose the quick model. The singing is nearly as clear as the full radio's: 89% of the words could be recognised, against 93%. See [the measurements](docs/PLAN.md#next-to-the-full-radio).

## Get it

1. Download the newest `Feedback-FM-Lite-Setup` from [Releases](../../../releases), and open it. It installs for you alone and never asks for an administrator.
2. Choose **Set up**. The app looks at your graphics card, asks for the key, and downloads the music model: about 7GB, once. You can pause it, or close the app, and it goes on where it stopped.
3. **Start.** Saved songs play until the first new one is ready.

Just want to listen to somebody else's station? Install it, skip the setup, and paste their link under **Join a friend**. Or open the link in any browser, without installing anything.

Windows may say it doesn't know the app, because it isn't signed: a certificate for that costs money. **More info**, then **Run anyway**.

### What you need

- Windows 10 or 11, 64-bit.
- To run a station: an NVIDIA graphics card with 4GB of memory, and 10GB of free disk space. To join a friend's, nothing else.
- A free [Gemini key](https://aistudio.google.com/apikey), with billing left off. Without it, the RJ understands simple requests only and there are lyrics for about 20 songs. After those, the band plays without a singer.

Your songs, settings and downloads are in `%LOCALAPPDATA%\FeedbackFMLite`. Uninstalling asks before it touches them. If there is no new music, look in `data\engine.log` there.

It starts with the careful music model. If two songs in a row take almost as long to make as to play, it changes to a quick one until you restart it: more than twice as fast, but the words are harder to make out. `ENGINE_SPEED=quick` or `careful` in `.env` settles it yourself.

If it runs out of graphics memory, close other programs that use the card, or put `ENGINE_OPTIONS=--vae-chunk 128` in `.env`.

## What is different from the full radio

| | Full | Lite |
|---|---|---|
| Music | ACE-Step 1.5, the careful model, 32 steps | the same model, stored more roughly (5 bits instead of 8), or a quick one on slow computers |
| Runs in | PyTorch, whole model in memory | a small C++ program, one part of the model at a time |
| Finding the singer, timing the lyrics | graphics card | processor |
| Checks that the main instrument can be heard | yes, and tries once more if not | no |
| Backup voices | Chatterbox, then Kokoro | Kokoro |

## Using it

- **Ask for anything.** Type, or hold the microphone (or T) and talk: your words show up as you say them. Press it once instead, and they wait in the box so you can change them before sending. The one that's playing always gets to finish. When yours is ready the RJ says so, and **Play now** glows on the lyrics if you can't wait.
- **Thumbs.** Up plays more like it. Down skips it and plays less like it. **For you**, the mixer with nothing chosen, picks genres by them; on other stations they shape everything you left open. The settings show what it has learnt and can forget it. All of it stays in `data/taste.json`, except that a short summary goes to Gemini with each request for lyrics.
- **Mix genres.** Pick up to five, in any combination, and set how much of each. The sliders don't move each other; the percentages show how they compare. On the disc, drag the notch between two genres to move the border, or drag a genre's own stretch towards the middle or back out. You can also type a percentage. Nothing changes until you press **Tune in**. **Put it back** forgets the changes. Each song leans on two of your genres, and they take turns as often as the percentages say.
- **Add a genre or an instrument**: type in the search box above the list. It suggests about 1,300 more genres and 32 instruments, all from the music model's own training, and won't add one the model has never met. Gemini works out how a new genre usually sounds; without it, it borrows from the nearest one. The × takes it off the mixer again. They are kept in `data/own.json`.
- **Presets**, under the mixer, has your saved mixes and a dozen ready-made ones. Choosing one tunes in straight away.
- **Mix instruments** the same way, to bring some of them forward.
- **Name a song to go by.** "Play songs like Dead Battery" takes that song's genre, tempo, key and sound, whatever is playing. "More like this" is about the song that's on.
- **Coming up** is yours to arrange. The + next to a saved song adds it to the queue. Drag the dots to reorder, or select them and use the arrow keys. **Clear added** takes out everything that was added, and the station's own songs stay.
- **The three dots** next to a song, or next to **Save song** for the one that's playing: play next, add to the queue, make more like it, download, rename, delete. A download is an MP3 named after the song.
- **Other languages.** Ask for songs in Hindi, Spanish or about fifty others, and for English again whenever you like. Songs also go back to English when you move on to other genres. How well it sings differs by language.
- **Save this mix** keeps it as a station of your own, in `data/stations.json`. **Fine-tune** opens everything else: tempo, key, mood, singer, language and more.
- **Click the lyrics** to see all of them. Click a line to go there, or anywhere else to close them. The page takes its colours and its moving background from the genre that's playing, and every instrument and voice bleeds in from the edge in its own colour while it plays. In the middle they make one colour.
- **Settings** is in parts: **Accessibility** (dark or light, bigger words, stronger contrast, less movement), **Sound** (the crossfade), **Talking**, **Shortcuts**, **Your taste** (what it has learnt, and making two versions of a song to ask which is better) and **Behind the scenes**. Your key, the quality of the songs and your files are in the app's own settings, one click away.
- **Click the RJ's name** for who is on air, their voice and accent, answers in writing only, or no RJ at all.
- **Keys**: space to play or pause, hold T to talk, `/` to type, N and P for the next and previous song, the arrows to jump 10 seconds, L to like, S to save, M to mute, and `?` for the list. The keyboard's media keys and a headset's buttons work too, also while you're in another window.

### Go live

**Go live**, at the top, gives you a link after up to a minute. Choose what it is first, or switch while you're live:

- **Station**: people listen and send in requests, and you decide. It can also go [on the public list](#public-stations).
- **Listen together**: for friends. They get the same page as you, and what they press happens on your radio: play and pause, skip, the mixer, the queue, saving songs, and talking to the RJ. Everybody sees who did what, and everybody sees the conversation with the RJ, your side of it too. Deleting, renaming, forgetting what the radio has learnt, and going live itself stay with you. So only give this link to people you'd hand the remote to.

  Would you rather keep the controls? Switch off **Friends can use all the controls**, also while you're live. They then see what's coming up, add your saved songs to the queue, and vote to skip, which takes more than half of them. Their requests go on air without asking you, unless you switch that off.

**The link opens in a browser, or in the app.** On Windows the page offers to open the app, if they have it, and nothing happens if they don't. They can also paste it under **Join a friend**.

Whoever has the link hears the music and the RJs at the same moment as you, with the lyrics, and can send in requests. It is a free Cloudflare quick tunnel: no account, nothing to set up. The first time, it downloads Cloudflare's own program (56MB) into `models/`.

- **They hear** the songs and everything the RJs say out loud, including their answers to you. **They never get** the sound of your voice. On a station they don't get what you type, your saved songs or any controls either: their page has a small server of its own, where those don't exist. Friends with the controls go through that same server, which passes on a fixed list of things and nothing else.
- **Requests** are added together, one vote each: "7 listeners. Most asked for: jazz (3), soul (2)." **Play this** puts that on air, **Not now** clears it, and **One by one** lets you choose. Or let them go on air by themselves, at most one change at a time.
- **Nobody can talk the radio into anything else.** A request can only choose a genre, tempo, mood, instrument, kind of song and a few plain words to sing about. Anything you've ruled out stays out. Songs about people, adverts and orders are dropped. What a song is about is judged by an AI, so a rude one can slip through now and then: leave the switch for automatic requests off if that matters.
- **Copy for Discord** gives another link, for the [Discord bot](../discord-bot/). Everyone on that server can pause, skip, go back and use the thumbs on your radio, until you stop. Only paste it there.
- **In your own Discord server**: press the Discord icon on the app's first page. It walks you through making a bot of your own, which takes a few minutes, and then gives you the link that adds it to your server. While you're live, anyone there types `/play` in a voice channel.
- Your PC has to stay on, and the link is new every time. There is room for 40 listeners, each using about 0.2 Mbit/s of your upload. Cloudflare means these links for trying things out, so they come without promises.

### Public stations

**Turn the dial**, on the app's first page, goes through the stations that other people have put on the public list, like channels on a radio. Use the arrows, the arrow keys, a swipe, or click a station on the dial. Choose a genre, or describe a mood: "rainy late night drive". In the app, Gemini looks for it with your own key. Without one, and on the website, the words are compared with the genres, moods and names.

To put yours on it, choose **Station** under **Go live**, tick **Put it on the public list** and give it a name. It is off unless you want it.

- **Strangers see** its name and the line under it, the genres and moods, the song, the RJs and how many people listen. They can listen and send requests, and nothing else.
- **Copy its public address** gives a link that stays the same every time you go live, unlike the ordinary one.
- A link that has been on the list can't be turned into **Listen together** until you stop and go live again, so no stranger ever gets your controls.
- It leaves the list when you stop. Your PC makes the music and sends it to every listener, up to 40.
- **Report** is next to the station you're listening to. Three people reporting one hide it until somebody has looked at it.

## What leaves your computer

Songs, thumbs and stations stay here. Sent to Google's Gemini: what you type, **the sound of your voice while you hold the button**, the station's settings, the names of your songs, the recent conversation and the summary of what you like. On the free tier, Google may use it to improve its products. To keep your voice here, put `LIVE=off` in `.env`, or set the RJ to writing or off: speech is then turned into text on this computer.

While you're live, listeners' requests go to Gemini too, without anything about who sent them, and so does what friends type or say to the RJ. All of them together share your free limit, and Cloudflare carries the sound.

While your station is on the public list, the list (a small program on Cloudflare) knows its link and what is shown there. It tells people apart by a scrambled form of their internet address, to count reports and to keep out stations that were removed. Searching by mood in the app sends Gemini your words and what the list shows.

Apart from the listeners' page while you're live, the radio only answers to this computer. Keys stay in `.env` and never reach the browser. Old songs are deleted automatically; saved ones never are.

## From the code

You need [uv](https://docs.astral.sh/uv/). Double-click `start.bat`: the first time, it installs what it needs, asks for the key and downloads the models. Then it opens the radio in your browser. `start.bat --mock` plays synthesizer songs, without a graphics card or big downloads.

Or by hand, with the key in a copy of `.env.example` called `.env`:

```
uv sync
.venv\Scripts\python scripts\get_models.py       # once
.venv\Scripts\python scripts\start.py            # then open http://127.0.0.1:8020
```

The music engine is [acestep.cpp](https://github.com/ServeurpersoCom/acestep.cpp). Its author offers the ready-made Windows version on their own site rather than on GitHub, without published fingerprints. The script only accepts the exact files this project was made with, but nobody else has vouched for them. To be independent of that site, build it from its source and put the result in `engine/`.

The script also fetches NVIDIA's own maths library from the Python package index. Without it, the engine would quietly use the processor and be far too slow.

To make the app and its installer, in `build/`:

```
uv sync --group app
desktop\try.bat                          # opens the app from here, without installing
.venv\Scripts\python desktop\build.py
.venv\Scripts\python -m desktop                  # or only open the app's window, from the code
```

## How it works

```
browser  <──>  app/main.py  ──>  app/station.py ──> Gemini: understands, talks, writes lyrics
(web/)         web server        the station    ──> engine/ace-server.exe: makes the songs, one at a time
```

`providers/engine.py` orders a song and collects it. `unmix.py` finds the singer in it, `timing.py` works out when each line is sung. The rest is the full radio's.

`desktop/` is the app around it: `app.py` opens the window and starts the radio as a program of its own, `desk.py` is the first page's little server, `setup.py` does the downloads (pinned in `assets/downloads.json`), and `links.py` decides which links may open.

## Tests

```
.venv\Scripts\python -m pytest -n 6
```

## Licence

[MIT](LICENSE): use it, change it and share it, also commercially, as long as the copyright notice with the author's name stays in every copy. If you build something with it, a visible mention with a link here is appreciated.

What it is built on: ACE-Step 1.5 and acestep.cpp are MIT. The singer finder is a free model from Ultimate Vocal Remover. The backup voice is Kokoro (Apache 2.0); the typeface is Anybody (OFL, in `web/fonts`). It learns how words sound from Misaki's dictionaries (Apache 2.0).

Nothing in the app is GPL. The licences of everything inside it are in its settings, under **Licences**.
