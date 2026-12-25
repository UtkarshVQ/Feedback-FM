# AI radio

A nonstop AI radio station with a host you can talk to. Under construction: see [docs/PLAN.md](docs/PLAN.md).

## Set up

```
uv sync
```

## Run it

```
.venv\Scripts\python scripts\start.py          # real songs: needs an 8GB NVIDIA GPU and ACE-Step
.venv\Scripts\python scripts\start.py --mock   # synthesizer songs: no GPU
```

Then open http://127.0.0.1:8000 and press **Switch on**. Neither needs an API key. Saved songs play while the music model loads. Stop it with Ctrl+C.

ACE-Step lives in its own folder next to this one: see [step0/REPORT.md](step0/REPORT.md). The first song also downloads a 320MB vocal separation model. If the radio has trouble with the music server, look in `data/music_server.log`.

## Tests and tools

```
.venv\Scripts\python -m pytest -n 6
.venv\Scripts\python scripts\try_it.py                 # see how messages are understood
.venv\Scripts\python scripts\preview_transitions.py    # transitions between real songs (needs the step 0 clips)
```
