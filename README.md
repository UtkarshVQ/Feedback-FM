# Feedback FM

A nonstop radio station that writes and plays its own songs, with a host you can talk to. Say "slower, and more sax" and the RJ answers out loud, then plays something new that fits. It's a Windows app that makes the music on your own PC, and every service it uses is free.

![The radio in a browser: lyrics on a stage that takes its colours from the music, the RJ, the genre mixer and the queue](docs/screenshot.png)

- **Endless original songs**, sung, with lyrics that follow along. Every song is arranged differently, and no two share their lyrics.
- **Two RJs**, Rakim and Luna, who talk, listen, can be interrupted, and can be switched off.
- **It learns.** Use the thumbs and it leans towards what you like, without you having to describe it.
- **A mixer instead of a list**: put any five genres or instruments together, add your own from about 1,300 more, and save the mixes you like.
- **Go live**: share a link, and others listen along in the app or a browser, send in requests, or queue songs together with you.
- **Public stations**: put yours on the list, and turn the dial through everybody else's.
- **Lyrics with real craft**: rhymes that run over several syllables, in every genre and language, without having to ask.
- **On Discord**: a [bot](discord-bot/) plays a live station in a voice channel, with buttons to pause, skip and rate the songs.

## Which one?

| | Feedback FM | [Feedback FM Lite](lite/) |
|---|---|---|
| For | an NVIDIA card with 8GB of memory or more | one with 4GB, such as a laptop's |
| Installer | `Feedback-FM-Setup` | `Feedback-FM-Lite-Setup` |
| Download during setup | about 12GB | about 7GB |
| Sound | the best it can do | nearly as clear: [how they compare](lite/docs/PLAN.md#next-to-the-full-radio) |
| Code | this folder | [`lite/`](lite/) |

Both installers are under [Releases](../../releases). To only listen along with a friend, either will do, and so will a browser.

Want to hear it first? The [demo](#the-demo) is a recorded evening that runs in any browser.

## Get it

1. Download the newest `Feedback-FM-Setup` from [Releases](../../releases), and open it. It installs for you alone and never asks for an administrator.
2. Choose **Set up**. The app looks at your graphics card, asks for the key, and downloads the music model: about 12GB, once. You can pause it, or close the app, and it goes on where it stopped.
3. **Start.** Saved songs play until the first new one is ready, for a minute or two.

Just want to listen to somebody else's station? Install it, skip the setup, and paste their link under **Join a friend**. Or open the link in any browser, without installing anything.

Windows may say it doesn't know the app, because it isn't signed: a certificate for that costs money. **More info**, then **Run anyway**.

### What you need

- Windows 10 or 11, 64-bit.
- To run a station: an NVIDIA graphics card with 8GB of memory (tested on an RTX 3060 Ti), and 22GB of free disk space. To join a friend's, nothing else.
- A free [Gemini key](https://aistudio.google.com/apikey), with billing left off. Without it, the RJ understands simple requests only and there are lyrics for about 20 songs. After those, the band plays without a singer.

Your songs, settings and downloads are in `%LOCALAPPDATA%\FeedbackFM`. Uninstalling asks before it touches them. If there is no new music, look in `data\music_server.log` there.

## Using it

- **Ask for anything.** Type, or hold the microphone (or T) and talk: your words show up as you say them. Press it once instead, and they wait in the box so you can change them before sending. A new song takes about a minute to make, and the one that's playing always gets to finish. When yours is ready the RJ says so, and **Play now** glows on the lyrics if you can't wait.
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
- **Copy for Discord** gives another link, for the [Discord bot](discord-bot/). Everyone on that server can pause, skip, go back and use the thumbs on your radio, until you stop. Only paste it there.
- **In your own Discord server**: press the Discord icon on the app's first page. It walks you through making a bot of your own, which takes a few minutes, and then gives you the link that adds it to your server. While you're live, anyone there types `/play` in a voice channel.
- Your PC has to stay on, and the link is new every time. There is room for 40 listeners, each using about 0.2 Mbit/s of your upload. Cloudflare means these links for trying things out, so they come without promises.

### Instruments

The music model treats instruments as suggestions, so each song is built around one of the unusual ones on your list, which opens the song and plays a solo. They take turns. The radio listens to the result, and if the instrument is missing it makes the song once more. Put one **in front** to have it in every song. Names are loose: "synth" is any kind of synth, and you can type one that isn't listed. Some rarely come through: see [the measurements](docs/PLAN.md#instruments).

### Public stations

**Turn the dial**, on the app's first page, goes through the stations that other people have put on the public list, like channels on a radio. Use the arrows, the arrow keys, a swipe, or click a station on the dial. Choose a genre, or describe a mood: "rainy late night drive". In the app, Gemini looks for it with your own key. Without one, and on the website, the words are compared with the genres, moods and names.

To put yours on it, choose **Station** under **Go live**, tick **Put it on the public list** and give it a name. It is off unless you want it.

- **Strangers see** its name and the line under it, the genres and moods, the song, the RJs and how many people listen. They can listen and send requests, and nothing else.
- **Copy its public address** gives a link that stays the same every time you go live, unlike the ordinary one.
- A link that has been on the list can't be turned into **Listen together** until you stop and go live again, so no stranger ever gets your controls.
- It leaves the list when you stop. Your PC makes the music and sends it to every listener, up to 40.
- **Report** is next to the station you're listening to. Three people reporting one hide it until somebody has looked at it.

## What leaves your computer

Songs, thumbs and stations stay here. Sent to Google's Gemini: what you type, **the sound of your voice while you hold the button**, the station's settings, the names of your songs, the recent conversation and the summary of what you like. On the free tier, Google may use it to improve its products. To keep your voice here, put `LIVE=off` in `.env`, or set the RJ to writing or off: speech is then turned into text on this computer. The words you see while you talk are always made here.

While you're live, listeners' requests go to Gemini too, without anything about who sent them, and so does what friends type or say to the RJ. All of them together share your free limit, and Cloudflare carries the sound.

While your station is on the public list, the list (a small program on Cloudflare) knows its link and what is shown there. It tells people apart by a scrambled form of their internet address, to count reports and to keep out stations that were removed. Searching by mood in the app sends Gemini your words and what the list shows.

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

## From the code

You need [uv](https://docs.astral.sh/uv/). Double-click `start.bat`: the first time, it installs what it needs, asks for the key and downloads the models. Then it opens the radio in your browser. `start.bat --mock` plays synthesizer songs, without a graphics card or big downloads.

Or by hand, with the key in a copy of `.env.example` called `.env`:

```
uv sync
.venv\Scripts\python scripts\get_models.py       # once
.venv\Scripts\python scripts\start.py            # then open http://127.0.0.1:8000
```

The songs are made by [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5), which runs in its own process with its own Python. The app installs that by itself. From the code, put it in a folder called `ACE-Step-1.5` next to this one, set up as its own README says (tested with its commit `2e59c9d`), or set `ACESTEP_HOME` to where it is.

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
(web/)         web server        the engine     ──> ACE-Step: makes the songs, in its own process
```

`station.py` keeps three songs ready and owns the clock. A request changes the station's settings, drops the songs that no longer fit and makes a new one. `arrange.py` decides how the band plays each song and `prompts.py` puts that into words for the music model. Whenever something fails, something simpler takes over: rules for Gemini, local voices for the live one, saved songs for new ones. [docs/PLAN.md](docs/PLAN.md) has every decision and why.

`broadcast.py` is the listeners' own server, `directory.py` talks to the public list, `callers.py` reads their requests and `tunnel.py` gets the link.

`desktop/` is the app around it: `app.py` opens the window and starts the radio as a program of its own, `desk.py` is the first page's little server, `setup.py` does the downloads (pinned in `assets/downloads.json`), and `links.py` decides which links may open.

## Where things are

| Folder | What's in it |
|---|---|
| `app/` | the station: engine, RJs, genres, song writing, and a provider for each service |
| `music_server/` | runs ACE-Step in its own process, and listens to what it made |
| `web/` | the page |
| `desktop/` | the app: its window, first page and installer |
| `directory/` | the list of public stations, and its website: runs on Cloudflare's free plan |
| `discord-bot/` | plays a live station in a Discord voice channel: a small program of its own |
| `lite/` | Feedback FM Lite, complete in itself: its own code, tests and README |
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

What it is built on: ACE-Step 1.5 is MIT. The instrument listener is MIT's Audio Spectrogram Transformer (BSD). The backup voices are Chatterbox Turbo (MIT) and Kokoro (Apache 2.0); where their voices come from is in [assets/voices/README.md](assets/voices/README.md). The typeface is Anybody (OFL, in `web/fonts`). The backup voice learns how words sound from Misaki's dictionaries (Apache 2.0).

Nothing in the app is GPL. The licences of everything inside it are in its settings, under **Licences**.
