# Feedback FM

A nonstop radio station that writes and plays its own songs, with a host you can talk to. Say "slower, and more sax" and the RJ answers out loud, then plays something new that fits. It runs on your own PC, and every service it uses is free.

![The radio in a browser: lyrics on a stage that takes its colours from the music, the RJ, the genre mixer and the queue](docs/screenshot.png)

- **Endless original songs**, sung, with lyrics that follow along. Every song is arranged differently, and no two share their lyrics.
- **Two RJs**, Rakim and Luna, who talk, listen, can be interrupted, and can be switched off.
- **It learns.** Use the thumbs and it leans towards what you like, without you having to describe it.
- **A mixer instead of a list**: put any five genres or instruments together, add your own from about 1,300 more, and save the mixes you like.
- **Go live**: share a link, and others listen along and send in requests, or queue songs together with you.

Only 4GB of graphics memory? Feedback FM Lite is a separate project with the same radio, made for that.

Want to hear it first? The [demo](#the-demo) is a recorded evening that runs in any browser.

## What you need

- Windows with an NVIDIA graphics card with 8GB of memory (tested on an RTX 3060 Ti). Without one, `--mock` plays synthesizer music.
- [uv](https://docs.astral.sh/uv/), and [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5) in a folder called `ACE-Step-1.5` next to this one, set up as its own README says (tested with its commit `2e59c9d`). Or set `ACESTEP_HOME` to where it is.
- A free [Gemini key](https://aistudio.google.com/apikey), with billing left off. Without it, the RJ understands simple requests only and there are lyrics for about 20 songs. After those, the band plays without a singer.

## Set up

Download or clone this project, and double-click `start.bat` in its folder. The first time, it installs what it needs, asks for your Gemini key, and downloads the backup voices and hearing (about 1.4GB). Then it opens the radio in your browser. After that, the same double-click just starts it.

To hear it without a graphics card, run `start.bat --mock` in a terminal in that folder: synthesizer songs, and no big downloads first.

Or do it by hand:

```
uv sync
.venv\Scripts\python scripts\get_models.py    # backup voices and hearing, about 1.4GB, once
```

Copy `.env.example` to `.env` and paste in the key.

## Run it

```
.venv\Scripts\python scripts\start.py          # real songs
.venv\Scripts\python scripts\start.py --mock   # synthesizer songs, no graphics card
```

Double-click `start.bat`, or start it in a terminal as above and open http://127.0.0.1:8000. Press play. Saved songs play for the first minute or two while the music model loads. The first time, that takes longer: it downloads the music model (4.8GB), and two small ones that separate the singing and listen for instruments (about 700MB). Stop it with Ctrl+C. If there is no new music, look in `data/music_server.log`.

## Using it

- **Ask for anything.** Type, or hold the space bar and talk. A new song takes about a minute to make, and the one that's playing always gets to finish. When yours is ready the RJ says so, and **Play now** glows on the lyrics if you can't wait.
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

### Instruments

The music model treats instruments as suggestions, so each song is built around one of the unusual ones on your list, which opens the song and plays a solo. They take turns. The radio listens to the result, and if the instrument is missing it makes the song once more. Put one **in front** to have it in every song. Names are loose: "synth" is any kind of synth, and you can type one that isn't listed. Some rarely come through: see [the measurements](docs/PLAN.md#instruments).

## What leaves your computer

Songs, thumbs and stations stay here. Sent to Google's Gemini: what you type, **the sound of your voice while you hold the button**, the station's settings, the names of your songs, the recent conversation and the summary of what you like. On the free tier, Google may use it to improve its products. To keep your voice here, put `LIVE=off` in `.env`, or set the RJ to writing or off: speech is then turned into text on this computer.

While you're live, listeners' requests go to Gemini too, without anything about who sent them, and Cloudflare carries the sound.

Apart from the listeners' page while you're live, the radio only answers to this computer. Keys stay in `.env` and never reach the browser. Old songs are deleted automatically; saved ones never are.

## The demo

A recorded evening: real requests, the RJ's real answers and the songs that came of them, in the real player. It is a folder of plain files, so it needs no server, graphics card or key, and any free web host will do. Clean mode was on when it was recorded.

```
.venv\Scripts\python scripts\build_demo.py --serve    # writes dist/, and shows it at http://127.0.0.1:8080
```

To put it online for free, upload the `dist` folder:

- **Cloudflare Pages** or **Netlify**: create a site by dragging the folder into the browser.
- **GitHub Pages**: push the contents of `dist` to a branch, then choose that branch under Settings, Pages.

To record a new evening, delete `demo/recording`, start the music server (it starts with the radio) and run `scripts\record_demo.py`. It takes about twenty minutes. The requests are at the top of that file.

## How it works

```
browser  <──>  app/main.py  ──>  app/station.py ──> Gemini: understands, talks, writes lyrics
(web/)         web server        the engine     ──> ACE-Step: makes the songs, in its own process
```

`station.py` keeps three songs ready and owns the clock. A request changes the station's settings, drops the songs that no longer fit and makes a new one. `arrange.py` decides how the band plays each song and `prompts.py` puts that into words for the music model. Whenever something fails, something simpler takes over: rules for Gemini, local voices for the live one, saved songs for new ones. [docs/PLAN.md](docs/PLAN.md) has every decision and why.

`broadcast.py` is the listeners' own server, `callers.py` reads their requests and `tunnel.py` gets the link.

## Where things are

| Folder | What's in it |
|---|---|
| `app/` | the station: engine, RJs, genres, song writing, and a provider for each service |
| `music_server/` | runs ACE-Step in its own process, and listens to what it made |
| `web/` | the page |
| `assets/` | songs and voices that come with the radio |
| `demo/`, `dist/` | the recorded evening, and the finished folder to upload |
| `scripts/`, `evaluation/`, `tests/` | tools, measurements, tests |
| `data/` | yours: saved songs, stations, taste. Never uploaded or committed |
| `docs/` | the plan, with every decision |

## Tests and tools

```
.venv\Scripts\python -m pytest -n 6
.venv\Scripts\python scripts\try_it.py                    # see how messages are understood
.venv\Scripts\python scripts\hear_voices.py               # hear the RJs talk between real songs
.venv\Scripts\python evaluation\run_corrections.py live   # 40 difficult messages: also "gemini" or "rules"
.venv\Scripts\python evaluation\long_run.py --minutes 30  # silence, failures, memory and disk
.venv\Scripts\python evaluation\make_pairs.py             # songs for the blind test at /blind.html
```

Results: [40 messages](evaluation/CORRECTIONS.md), [the blind test](evaluation/BLIND_TEST.md) and [the long run](evaluation/LONG_RUN.md).

## Licence

[MIT](LICENSE): use it, change it and share it, also commercially, as long as the copyright notice with the author's name stays in every copy. If you build something with it, a visible mention with a link here is appreciated.

What it is built on: ACE-Step 1.5 is MIT. The instrument listener is MIT's Audio Spectrogram Transformer (BSD). The backup voices are Chatterbox Turbo (MIT) and Kokoro (Apache 2.0); where their voices come from is in [assets/voices/README.md](assets/voices/README.md). The typeface is Anybody (OFL, in `web/fonts`). Their sound is polished with Spotify's pedalboard, which is GPLv3: fine for running this yourself, but if you distribute the app, the GPL applies to it. The demo doesn't include any of that code.
