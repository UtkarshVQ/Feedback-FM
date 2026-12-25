# Step 0: does local music generation work on a 3060 Ti?

Yes. 30 of 30 clips were generated: 10 instrumental and 5 vocal songs, each with the 0.6B LM and with DiT only, using the same prompts and seeds. "Worked" means the file is valid, the right length and not mostly silent. How it sounds is for a person to judge.

## Results

INT8, 0.6B LM on the `pt` backend, LM / text encoder / VAE moved to RAM when idle, DiT kept on the GPU.

| Mode | 45s clip | 90s clip | 120s clip | Peak VRAM, ACE-Step | Peak VRAM, whole GPU | Failed |
|---|---|---|---|---|---|---|
| 0.6B LM + DiT | 21s | 36-37s | 46-48s | 5.0GB | 7.0GB | 0 of 15 |
| DiT only | 6-7s | 9s | 10-11s | 4.5GB | 6.7GB | 0 of 15 |

Whole-GPU figures include about 2GB used by normal desktop apps. Loading the models took 68s with the LM and 38s without. Each length has only 4-6 clips per mode, so treat the ranges as typical, not worst case.

## Findings

1. **Do not offload the DiT.** The lowest-VRAM setting (3.9GB) leaks 3-7GB of system memory per song on Windows. DiT only crashed after 10 songs, with 77GB claimed. Keeping the DiT on the GPU costs about 1GB of VRAM, is faster, and stayed flat over 16 songs in both modes (LM about 17.7GB claimed, DiT only about 13.7GB). Longer runs are still untested.
2. **Songs end early.** Every clip had 1 to 17 seconds of silence at the end. Trim it, and count buffer time from the trimmed length.
3. **INT8 is not a REST API setting.** `music_server/launch.py` switches it on without changing ACE-Step.
4. **Jobs cannot be cancelled** through the REST API. Outdated results must be discarded.
5. **Exclusions are only prompt text.** The turbo model has no prompt guidance, so "no drums" is a request, not a guarantee.

## Suggested timeouts

About three times the slowest time seen, to be revisited after the long-run test.

| Mode | 45s | 90s | 120s |
|---|---|---|---|
| 0.6B LM + DiT | 65s | 110s | 145s |
| DiT only | 20s | 30s | 35s |

## Run it again

```
..\ACE-Step-1.5\.venv\Scripts\python step0\benchmark.py
python step0\report.py
```

Clips are not committed. The good ones are kept in `step0/output/songs`, with a page to hear them: `step0/output/listen.html`. ACE-Step commit tested: 2e59c9d.
