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

1. Run the engine on the graphics card. A first run worked as far as it got, but on the processor: NVIDIA's cuBLAS 13 was missing, and `get_models.py` now fetches it. Then measure memory (aim: 3GB at most), time per song, and how it sounds next to the full radio.
2. Choose the model and steps from that. If the model is too large, shrink it to Q5 or Q6 with `quantize.exe`.
3. If music plus processor work takes longer than the song plays, make the next song while the last one is being measured.
4. Try it on a real 3050 Ti laptop.

## No lyrics twice

The owner noticed the same lyrics in different genres. The log agreed: of 436 songs, about a third used one of the 11 stock lyrics, some 16 times. That happened whenever Gemini was overloaded, slow or offline. Gemini also repeated itself: "Floorboards" was written eight times.

- `app/songbook.py` remembers every song made, across restarts, in `data/songbook.json`. A song with a title that was used, or three whole lines in common with an earlier one, is never made. Songs from before it are known by their titles, from the log.
- Gemini is told the last 60 titles and gets a person, a thing and a turn to start from, out of 20,000 combinations instead of 20. In a test it still wrote "Clean Sheet" twice in nine songs, so the check stays. A repeat goes back once.
- With enough songs waiting, Gemini writes up to six spare lyrics. They are sung, once each, when it is unavailable. Then come stock lyrics, once each ever. When those are gone too, saved songs play until Gemini is back; without a key, the band plays instrumentals.
- When the main model is too slow, the second one is asked. Words also wait for the music model to load, instead of being written again every three seconds.
- "Carry Me Over (Late Mix)" had the words of "Carry Me Over", so it no longer comes with the radio.
- Two versions of one song in calibration still share their words, on purpose. So do copies the listener keeps.
