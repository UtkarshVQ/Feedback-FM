# Feedback FM Lite

Feedback FM for laptops: the nonstop AI radio with a host you can talk to, meant for graphics cards with 4GB of memory, such as the laptop RTX 3050 Ti. It is a project of its own. Nothing here reads or changes the full radio, and both can be installed on one PC.

![The radio in a browser: lyrics on a stage that takes its colours from the music, the RJ, the genre mixer and the queue](docs/screenshot.png)

On an RTX 3060 Ti it uses about 2GB of graphics memory and makes a two-minute song in about 20 seconds, plus about 40 on the processor to find the singer and time the lyrics. **It has never run on a 3050 Ti**, which is slower, so expect longer there. The singing is nearly as clear as the full radio's: 89% of the words could be recognised, against 93%. See [the measurements](docs/PLAN.md#next-to-the-full-radio).

## What you need

- Windows with an NVIDIA graphics card with 4GB, and 8GB of free disk space. Without a card, `--mock` plays synthesizer music.
- [uv](https://docs.astral.sh/uv/).
- A free [Gemini key](https://aistudio.google.com/apikey), with billing left off. Without it, the RJ understands simple requests only and there are lyrics for about 20 songs. After those, the band plays without a singer.

## Set up

Download or clone this project, and double-click `start.bat` in its folder. The first time, it installs what it needs, asks for your Gemini key, and downloads the music engine, the music model and the backup voices (about 7GB). Then it opens the radio in your browser. After that, the same double-click just starts it.

To hear it without a graphics card, run `start.bat --mock` in a terminal in that folder: synthesizer songs, and no big downloads first.

Or do it by hand:

```
uv sync
.venv\Scripts\python scripts\get_models.py    # the music engine, the music model and backup voices: about 7GB, once
```

The music engine is [acestep.cpp](https://github.com/ServeurpersoCom/acestep.cpp). Its author offers the ready-made Windows version on their own site rather than on GitHub, without published fingerprints. The script only accepts the exact files this project was made with, but nobody else has vouched for them. To be independent of that site, build it from its source and put the result in `engine/`.

The script also fetches NVIDIA's own maths library from the Python package index. Without it, the engine would quietly use the processor and be far too slow.

Copy `.env.example` to `.env` and paste in the key.

## Run it

```
.venv\Scripts\python scripts\start.py          # real songs
.venv\Scripts\python scripts\start.py --mock   # synthesizer songs, no graphics card
```

Double-click `start.bat`, or start it in a terminal as above and open http://127.0.0.1:8020. Press play. Saved songs play until the first new one is ready. Stop it with Ctrl+C. If there is no new music, look in `data/engine.log`. Keep a laptop plugged in: on battery the graphics card runs much slower.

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

- **Ask for anything.** Type, or hold the space bar and talk. The one that's playing always gets to finish. When yours is ready the RJ says so, and **Play now** glows on the lyrics if you can't wait.
- **Thumbs.** Up plays more like it. Down skips it and plays less like it. **For you**, the mixer with nothing chosen, picks genres by them; on other stations they shape everything you left open. The settings show what it has learnt and can forget it. All of it stays in `data/taste.json`, except that a short summary goes to Gemini with each request for lyrics.
- **Mix genres.** Pick up to five, in any combination, and set how much of each. The sliders don't move each other; the percentages show how they compare. On the disc, drag the notch between two genres to move the border, or drag a genre's own stretch towards the middle or back out. You can also type a percentage. Nothing changes until you press **Tune in**. **Put it back** forgets the changes. Each song leans on two of your genres, and they take turns as often as the percentages say.
- **Add a genre or an instrument**: type in the search box above the list. It suggests about 1,300 more genres and 32 instruments, all from the music model's own training, and won't add one the model has never met. Gemini works out how a new genre usually sounds; without it, it borrows from the nearest one. The × takes it off the mixer again. They are kept in `data/own.json`.
- **Presets**, under the mixer, has your saved mixes and a dozen ready-made ones. Choosing one tunes in straight away.
- **Mix instruments** the same way, to bring some of them forward.
- **Name a song to go by.** "Play songs like Dead Battery" takes that song's genre, tempo, key and sound, whatever is playing. "More like this" is about the song that's on.
- **Coming up** is yours to arrange. The + next to a saved song adds it to the queue. Drag the dots to reorder, or select them and use the arrow keys. **Clear added** takes out everything that was added, and the station's own songs stay.
- **The three dots** next to a song, or next to **Save song** for the one that's playing: play next, add to the queue, make more like it, download, rename, delete. A download is an MP3 named after the song.
- **Save this mix** keeps it as a station of your own, in `data/stations.json`. **Fine-tune** opens everything else: tempo, key, mood, singer and more.
- **Click the lyrics** to see all of them. Click a line to go there, or anywhere else to close them. The page takes its colours and its moving background from the genre that's playing, and every instrument and voice bleeds in from the edge in its own colour while it plays. In the middle they make one colour.
- **Settings** has a dark and a light look. **Calibration** there makes songs in two versions and asks which is better, to teach the radio your taste. It is off unless you want it.
- **Click the RJ's name** for who is on air, their voice and accent, answers in writing only, or no RJ at all.
- **Keys**: hold space to talk, `/` to type, K to play or pause, N and P for the next and previous song, the arrows to jump 10 seconds, L to like, S to save, M to mute, and `?` for the list. The keyboard's media keys and a headset's buttons work too, also while you're in another window.

### Go live

**Go live**, at the top, gives you a link after up to a minute. Choose what it is first, or switch while you're live:

- **Station**: people listen and send in requests, and you decide.
- **Listen together**: for friends. They also see what's coming up, add your saved songs to the queue under their own name, take their own out again, and vote to skip, which takes more than half of them. Their requests go on air without asking you, unless you switch that off. They can't pause, reorder or remove anything of yours.

Whoever has the link hears the music and the RJs at the same moment as you, with the lyrics, and can send in requests. It is a free Cloudflare quick tunnel: no account, nothing to set up. The first time, it downloads Cloudflare's own program (56MB) into `models/`.

- **They hear** the songs and everything the RJs say out loud, including their answers to you. **They don't get** your voice, what you type or any controls, and on a station they can't see your saved songs: their page has a small server of its own, where those don't exist.
- **Requests** are added together, one vote each: "7 listeners. Most asked for: jazz (3), soul (2)." **Play this** puts that on air, **Not now** clears it, and **One by one** lets you choose. Or let them go on air by themselves, at most one change at a time.
- **Nobody can talk the radio into anything else.** A request can only choose a genre, tempo, mood, instrument, kind of song and a few plain words to sing about. Anything you've ruled out stays out. Songs about people, adverts and orders are dropped. What a song is about is judged by an AI, so a rude one can slip through now and then: leave the switch for automatic requests off if that matters.
- Your PC has to stay on, and the link is new every time. There is room for 40 listeners, each using about 0.2 Mbit/s of your upload. Cloudflare means these links for trying things out, so they come without promises.

## What leaves your computer

Songs, thumbs and stations stay here. Sent to Google's Gemini: what you type, **the sound of your voice while you hold the button**, the station's settings, the names of your songs, the recent conversation and the summary of what you like. On the free tier, Google may use it to improve its products. To keep your voice here, put `LIVE=off` in `.env`, or set the RJ to writing or off: speech is then turned into text on this computer.

While you're live, listeners' requests go to Gemini too, without anything about who sent them, and Cloudflare carries the sound.

Apart from the listeners' page while you're live, the radio only answers to this computer. Keys stay in `.env` and never reach the browser. Old songs are deleted automatically; saved ones never are.

## How it works

```
browser  <──>  app/main.py  ──>  app/station.py ──> Gemini: understands, talks, writes lyrics
(web/)         web server        the station    ──> engine/ace-server.exe: makes the songs, one at a time
```

`providers/engine.py` orders a song and collects it. `unmix.py` finds the singer in it, `timing.py` works out when each line is sung. The rest is the full radio's.

## Tests

```
.venv\Scripts\python -m pytest -n 6
```

## Licence

[MIT](LICENSE): use it, change it and share it, also commercially, as long as the copyright notice with the author's name stays in every copy. If you build something with it, a visible mention with a link here is appreciated.

What it is built on: ACE-Step 1.5 and acestep.cpp are MIT. The singer finder is a free model from Ultimate Vocal Remover. The backup voice is Kokoro (Apache 2.0); the typeface is Anybody (OFL, in `web/fonts`). The voices are polished with Spotify's pedalboard, which is GPLv3: fine for running this yourself, but if you distribute the app, the GPL applies to it.
