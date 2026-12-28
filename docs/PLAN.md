# Plan: Feedback FM Lite

Goal: the same radio on a laptop RTX 3050 Ti (4GB), making songs faster than they play.

## Decisions

- **Its own folder, environment, ports (8020 and 8021), models and data.** It started as a copy of the full radio at `6a44214`. Fixes there have to be brought over by hand.
- **acestep.cpp instead of ACE-Step's own Python program.** It holds one part of the model at a time and needs no PyTorch.
- **The half-and-half model (sftturbo50, Q8, 2.4GB), 8 steps.** It should follow requests better than the fast model without the careful one's 32 or more steps. A guess until it has been heard next to the careful model in Q5 (1.6GB).
- **The singer is found on the processor**, so the card is free and nothing competes for its memory.
- **A small singer model (UVR 9482).** The larger one (Voc FT) took 2.6s for each 5.9s of music, this one 0.8s, and it still agrees well with Demucs, which the full radio uses.
- **Lyric times come from Whisper**, laid next to the words by the best overall match. Taking the longest match first put lines in the wrong chorus.

## Measured, on a desktop with 16 threads

| | |
|---|---|
| Finding the singer in 135 to 146s of music | 25 to 29s |
| Timing the lyrics | 9 to 11s |
| Agreement with Demucs, three songs (1 is identical) | 0.93 to 0.96 |
| Line times against the full radio's, two songs | typically 0.13 and 0.23s apart; 5 of 52 lines more than 1.5s apart |

Those line times used Demucs' singer. With this project's own, tried on one song: typically 0.25s apart, 2.1s at worst.

## Still to do

1. Run the engine: memory (aim: 3GB at most), time per song, and how it sounds next to the full radio.
2. Choose the model and steps from that. If the model is too large, shrink it to Q5 or Q6 with `quantize.exe`.
3. If music plus processor work takes longer than the song plays, make the next song while the last one is being measured.
4. Try it on a real 3050 Ti laptop.
