# AI radio

A nonstop AI radio station with a host you can talk to. Under construction: see [docs/PLAN.md](docs/PLAN.md).

## Set up

```
uv sync
.venv\Scripts\python scripts\get_models.py    # backup voices and hearing, about 1.4GB, once
```

Then copy `.env.example` to `.env` and paste in a free Gemini key. Nothing else is needed. The RJs speak and listen through Gemini Live, so **while you hold the button, the sound of your voice goes to Google**, along with typed messages, the station settings, the names of your songs and the recent conversation. On the free tier Google may use all of that to improve its products. The microphone is only on while you hold the button. To keep your voice on this computer, put `LIVE=off` in `.env`: speech is then turned into text here and only the text is sent, but the RJs sound much less human.

## Run it

```
.venv\Scripts\python scripts\start.py          # real songs: needs an 8GB NVIDIA GPU and ACE-Step
.venv\Scripts\python scripts\start.py --mock   # synthesizer songs: no GPU
```

Then open http://127.0.0.1:8000 and press play. You can pause, skip, go back and move around in a song like in any player, and set the crossfade between songs from off to 12 seconds. Turn the dial for another genre, hold the space bar to talk to the RJ, or type. Every two or three songs the RJs have a chat. Click the lyrics to see all of them. Without a key the RJ handles simple requests only. Saved songs play while the music model loads. Stop it with Ctrl+C.

ACE-Step lives in its own folder next to this one: see [step0/REPORT.md](step0/REPORT.md). The first song also downloads a 320MB vocal separation model. If the radio has trouble with the music server, look in `data/music_server.log`.

### Your own stations

**Design a station** puts one together from its parts: name, tempo, key, who sings, moods, instruments (including ones to ban), which instrument is in front, and what the songs are about. Saved stations sit at the front of the dial and live in `data/stations.json`. Fine-tune one by asking the RJ, then press **Save changes** to keep the result, or ask for a station by name.

The music model doesn't follow an instrument list exactly. In listening tests, about a third of the instruments asked for in unusual line-ups of three could be heard, and putting one in front made it stand out in about half the songs. The ones with a dashed outline are the least reliable.

### The RJs

Click the name at the top to choose who is on air, their manner, tone of voice and accent, to have them answer in writing only, or to switch them off. With the RJ off, you ask and the station changes without a word. In both of those modes your voice is turned into text on this computer.

## Tests and tools

```
.venv\Scripts\python -m pytest -n 6
.venv\Scripts\python scripts\try_it.py                 # see how messages are understood
.venv\Scripts\python scripts\hear_voices.py            # hear the RJs talk between real songs
.venv\Scripts\python evaluation\run_corrections.py live   # 40 difficult messages: also "gemini" or "rules"
.venv\Scripts\python evaluation\long_run.py --minutes 30  # silence, failures, memory and disk
.venv\Scripts\python evaluation\make_pairs.py             # songs for the blind test at /blind.html
```

Results: [evaluation/CORRECTIONS.md](evaluation/CORRECTIONS.md) and [evaluation/LONG_RUN.md](evaluation/LONG_RUN.md).

## Licences to know about

The backup voices are Chatterbox Turbo (MIT) and Kokoro (Apache 2.0). Where their voices come from: [assets/voices/README.md](assets/voices/README.md).

The backup voices' sound is polished with Spotify's pedalboard, which is GPLv3. That is fine for running this yourself; if you distribute the app, the GPL applies to it.
