# AI radio

A nonstop AI radio station with a host you can talk to. Under construction: see [docs/PLAN.md](docs/PLAN.md).

## Set up

```
uv sync
```

## Try what exists so far (step 1)

```
.venv\Scripts\python scripts\try_it.py      # type corrections, see how they are understood
.venv\Scripts\python -m pytest              # run the tests
```

This needs no API keys and no GPU. The music is a simple synthesizer standing in for ACE-Step.

## Real music (needs an 8GB NVIDIA GPU)

ACE-Step lives in its own folder next to this one. See [step0/REPORT.md](step0/REPORT.md). Start its server with:

```
..\ACE-Step-1.5\.venv\Scripts\python music_server\launch.py
```
