# AI radio

A nonstop AI radio station with a host you can talk to. Under construction: see [docs/PLAN.md](docs/PLAN.md).

## Set up

```
uv sync
```

## Try what exists so far (steps 1 and 2)

```
.venv\Scripts\python scripts\try_it.py                 # type corrections, see how they are understood
.venv\Scripts\python -m pytest                         # run the tests
.venv\Scripts\python scripts\preview_transitions.py    # transitions between real songs (needs the step 0 clips)
```

This needs no API keys and no GPU. The music is a simple synthesizer standing in for ACE-Step.

## Real music (needs an 8GB NVIDIA GPU)

ACE-Step lives in its own folder next to this one. See [step0/REPORT.md](step0/REPORT.md). Start its server with:

```
..\ACE-Step-1.5\.venv\Scripts\python music_server\launch.py
```

The first song also downloads a 320MB vocal separation model.
