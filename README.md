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

Then open http://127.0.0.1:8000 and press play. You can pause, skip, go back and move around in a song like in any player, and set the crossfade between songs from off to 12 seconds. Turn the dial for another genre, hold the space bar to talk to the RJ, or type. Every two or three songs the RJs have a chat. Without a key the RJ handles simple requests only. Saved songs play while the music model loads. Stop it with Ctrl+C.

ACE-Step lives in its own folder next to this one: see [step0/REPORT.md](step0/REPORT.md). The first song also downloads a 320MB vocal separation model. If the radio has trouble with the music server, look in `data/music_server.log`.

## Tests and tools

```
.venv\Scripts\python -m pytest -n 6
.venv\Scripts\python scripts\try_it.py                 # see how messages are understood
.venv\Scripts\python scripts\hear_voices.py            # hear the RJs talk between real songs
```

## Licences to know about

The backup voices are Chatterbox Turbo (MIT) and Kokoro (Apache 2.0). Where their voices come from: [assets/voices/README.md](assets/voices/README.md).

The backup voices' sound is polished with Spotify's pedalboard, which is GPLv3. That is fine for running this yourself; if you distribute the app, the GPL applies to it.
