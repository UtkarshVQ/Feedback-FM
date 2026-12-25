# AI radio

A nonstop AI radio station with a host you can talk to. Under construction: see [docs/PLAN.md](docs/PLAN.md).

## Set up

```
uv sync
.venv\Scripts\python scripts\get_models.py    # the RJs' voices and hearing, about 1.4GB, once
```

Then copy `.env.example` to `.env` and paste in a free Gemini key. Nothing else is needed. Google may use what is sent on the free tier to improve its products: that is your messages to the RJ (typed, or the text of what you said), the station settings, the names of your songs, and the recent conversation. Sound from your microphone never leaves this computer.

## Run it

```
.venv\Scripts\python scripts\start.py          # real songs: needs an 8GB NVIDIA GPU and ACE-Step
.venv\Scripts\python scripts\start.py --mock   # synthesizer songs: no GPU
```

Then open http://127.0.0.1:8000 and press play. You can pause, skip, go back and move around in a song like in any player, and choose what happens between songs: a crossfade, or an experimental AI blend. Every two or three songs the RJs have a chat. Without a key the RJ handles simple requests only. Saved songs play while the music model loads. Stop it with Ctrl+C.

ACE-Step lives in its own folder next to this one: see [step0/REPORT.md](step0/REPORT.md). The first song also downloads a 320MB vocal separation model. If the radio has trouble with the music server, look in `data/music_server.log`.

## Tests and tools

```
.venv\Scripts\python -m pytest -n 6
.venv\Scripts\python scripts\try_it.py                 # see how messages are understood
.venv\Scripts\python scripts\hear_voices.py            # hear the RJs, or give one a new voice
.venv\Scripts\python scripts\preview_transitions.py    # transitions between real songs (needs the clips in step0/output)
```

## Licences to know about

The RJs speak with Chatterbox Turbo (MIT). Where their voices come from: [assets/voices/README.md](assets/voices/README.md).

Tempo changes use Spotify's pedalboard, which is GPLv3. That is fine for running this yourself; if you distribute the app, the GPL applies to it.
