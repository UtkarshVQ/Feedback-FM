# Handoff between the two computers

Newest entry first. The routine is in [CLAUDE.md](CLAUDE.md). Git has the details of every change, so an entry only says what the other computer couldn't work out from the commits.

| Computer | Graphics card | Used for |
|---|---|---|
| PC | RTX 3060 Ti, 8GB | the main work, the full radio, installers |
| Laptop | RTX 3050 Ti, 4GB (i5-11300H, 16GB of memory) | testing Lite on the card it is meant for |

## Changes inside `lite/`

The laptop only has this repository. The PC also has Lite as a repository of its own, and merges it in here ("Bring lite/ up to date"). When the laptop has changed something in `lite/`, the PC takes it over **before** working on Lite again:

```
# in Feedback-FM, after pulling
git subtree split --prefix=lite -b lite-from-laptop
# in the Lite repository
git pull --no-rebase <path to Feedback-FM> lite-from-laptop
```

Checked on 2 January 2027: the split gives exactly the Lite repository's own commit (`466013a`), so this is an ordinary merge.

## Log

Copy this for a new entry:

```
### Date, computer: what it was about
- Changed:
- Checked:
- Unfinished:
- For the other computer:
```

### 2 January 2027, PC: the phone layout

- **Changed:** only `web/style.css`, in both versions, for screens under 900 px. The play button overlaps the tabs, which have a gap in the middle for it. The heart, the logo and the glow of the instruments are fixed, and very small phones (under 360 px) have their own sizes.
- **Checked:** screenshots at 320, 393 and 412 px, dark and light, in a test browser. Not on a real phone.
- **Laptop:** nothing to do.

### 2 January 2027, PC: the bot's switch, and phones stuck on "Connecting"

- Changed: the Go live panel shows the Discord bot and switches it. The radio passes that on to the app (`ask_the_app` in `app/main.py`); friends can't reach it.
- The phones: a radio that was running while `web/` got a new file refused to give that file to friends, and the page stopped there. It now gives friends every script in `web/` while they share the controls. Still, **restart the app after pulling**.
- Checked: a phone-sized page over a real link, with the bot off. All tests in both versions.
- Unfinished: the switch was tried with a stand-in bot, not with Discord.
- For the other computer: nothing.

### 2 January 2027, PC: the music plays on behind the home page, and a new volume

- Changed: see **Unreleased** in `CHANGELOG.md`, and "Leaving the room" in `docs/PLAN.md`.
- Checked: all tests in both versions; the whole way out, back, to the dial and off again in a browser with a stand-in radio.
- Unfinished: not tried in the app's real window, and nobody has judged the "through the wall" sound by ear (`OUTSIDE` in `web/player.js` sets it).
- For the other computer: nothing.

### 2 January 2027, PC: lyrics, talking, settings and the volume

- Changed: see **Unreleased** in the new `CHANGELOG.md`, which is kept from now on. Your measurements are in `lite/README.md` and `lite/docs/PLAN.md`.
- Checked: all tests in both versions; pages in a browser with a stand-in radio and a recorded voice; real lyrics from Gemini in seven styles.
- Unfinished: nobody has heard the new lyrics sung by the music model yet. No installers until the owner says so.
- For the other computer: talking now also uses Whisper on the processor (about one look every two seconds on the PC while it makes a song). Please see how that feels on the i5 while a song is being made, and say so here if the music or the words suffer. It can be switched off in Settings, Talking.

### 2 January 2027, Laptop: first run of Lite on an RTX 3050 Ti

- Changed: added `CLAUDE.md` and this file. Nothing in `app/`, `web/` or `lite/`.
- Checked: all of Lite's tests pass (one is skipped). `test_the_bot_runs_as_a_program_of_its_own` needs `uv sync --group app`; without it, it fails for want of `discord`. The radio works with real songs and Gemini Live.
- **Lite makes songs faster than they play on a 3050 Ti, with either model.** The same 136s song, made once per row:

  | | Music | Finding the singer | Timing the words | Total | Of the song's length | Most graphics memory |
  |---|---|---|---|---|---|---|
  | Careful, about 1400 MHz | 47s | 37s | 8s | 91s | 0.67 | 1.9GB |
  | Careful, held at 1200 MHz | 50s | 39s | 8s | 97s | 0.71 | 1.9GB |
  | Quick, about 1400 MHz | 17s | 37s | 10s | 64s | 0.47 | 2.1GB |

- The radio itself, quick model at 900 MHz, 5.5 minutes: five songs in 44 to 61s each, three waiting at the end, no silence, 77C at most. At 1700 MHz, 5 minutes: four songs in 49 to 52s each, no silence, 85C at most.
- On a laptop stand, two songs in a row: careful at 900 MHz took 105s (0.77 of the song's length) at 77C; at 1300 MHz it reached 85C. Quick took 60s at 1700 MHz and 61s at 1300. With the quick model most of the time goes to the processor (singer and words), so a faster card hardly helps: that is where Lite could still gain.
- This laptop is not a healthy example. Its cooler can't keep up: with the careful model the card reached 88C, also with both fans above 5000 rpm. So a healthy laptop may do better than these numbers.
- Its power sensor is broken as well (it reports 752W, and the driver then holds the card at 210 MHz). Worked around with github.com/SimphiweGithub/Nvidia-RTX-Mobile-210MHz-Fix v3.2.3, in `C:\Tools\nv-210mhz` on the laptop. It is undone by itself at 87C, and an NVIDIA driver update may remove it. If songs suddenly take four times as long, check `nvidia-smi` for 752W first.
- On the laptop, use `ENGINE_SPEED=quick` (set in its `lite/.env`). The "GPU mode" shortcut on its desktop (`C:\Tools\gpu-mode`) holds the card at 1300 MHz for music or 1700 for games. For the careful model it should be 900.
- Unfinished: nobody has judged the songs by ear. The careful model hasn't been tried for longer on a laptop that cools well.
- For the other computer: `lite/README.md` still says Lite has never run on a 3050 Ti, and point 1 under "Still to do" in `lite/docs/PLAN.md` can now be answered with the table above. Also correct what is written here about the Lite repository if it is wrong: it was worked out from the commits.
