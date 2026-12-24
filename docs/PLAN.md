# Build plan

Stop after every step: explain the key decisions, say how to test it, commit.

## Rules that apply throughout
- Free services only: ACE-Step 1.5 2B turbo (local), Gemini Flash-Lite free tier, Kokoro on CPU. Mocks and the rule-based parser always work without keys or a GPU.
- ACE-Step runs as a separate process in its own folder and environment.
- One GPU job at a time. ACE-Step can't cancel a job, so outdated results are discarded and the newest revision goes first.
- Bind to localhost, keep keys server-side, delete old audio automatically.
- Never imitate real artists. Never mock real private people.

## Step 0: prove the music works
10 instrumental clips and 5 vocal songs at 45, 90 and 120 seconds, with the 0.6B LM and with DiT only. Report time, peak VRAM and failures, then stop for listening.

Done: 30 of 30 clips worked. See [step0/REPORT.md](../step0/REPORT.md). 

After listening:
- Instrumentals use DiT only, vocal songs use the 0.6B LM. One server does both.
- The LM looped four beats for a whole ambient song, another reason to keep it off instrumentals. Step 2 should flag songs that loop.
- "No drums" in the prompt still gave percussion. `step0/followup.py` compares wordings.
- The favourite joke was "Who Ate My Leftovers": short, deadpan, played straight, with a twist in the last line. The longer pile-ups of silly things were "a bit meh". Gemini's lyric instructions should aim for the first kind.

## Step 1: models, mocks and saved audio
- Station state: genre, BPM, key, mood, instruments, exclusions, plus station type (instrumental, vocal, unhinged; default instrumental), topics and clean mode.
- Mock music, LLM, lyrics and speech. Fallback tracks and jingles.

## Step 2: audio analysis and transitions
- Estimate BPM and key from the audio with confidence scores. Trim silence, normalise loudness.
- Find where the vocals are: intro, outro and instrumental gaps, with a confidence score.
- All transition rules in one readable, editable file:
  - small change, compatible tempo and key: beat-aligned crossfade
  - big change or low confidence: static, a jingle or the DJ
  - songs with vocals: blend only in intros, outros or instrumental gaps; if none is found with confidence, let the song end and use static or a jingle
  - the DJ never talks over vocals

## Step 3: station engine
- ACE-Step adapter: DiT only for instrumentals, LM for vocals, and the drum-free wording that worked best.
- Two songs buffered. Corrections sent close together are combined. First song after a correction is about 45 seconds, then 90-120.
- Timeouts come from the step 0 results.
- Undo, "more like this" and "keep this vibe".
- Two versions of a song only when the buffer is healthy; any correction takes priority over the second version.
- Metrics: DJ acknowledgement time and audible change time measured separately, plus buffer, failures, cost.

## Step 4: real LLM, lyrics and speech
- Gemini turns corrections into station state; rate limits fall back to the parser.
- Gemini writes original comedy lyrics: verse and chorus tags, a strong hook, a running joke, length matched to the song. If it is rate limited, use a saved set of original lyrics.
- Listener topic suggestions go through the same safety check as lyrics.
- Safety check on topics, lyrics and style prompts: no real artists as a style ("sounds like X" becomes a description of the genre), no jokes about real private people. Clean mode also blocks swearing and adult themes.
- Kokoro DJ on CPU.

## Step 5: player and radio interface
Tuning dial with static, now playing, lyrics, how each correction was understood, topic box, station type switch, clean mode, version A/B rating.

## Step 6: evaluation
- 40 test corrections (vague, contradictory, "no drums"); expected answers written or approved by the owner.
- Long-run test: dead air, failures, memory growth, disk use.
- Blind-rating page: request accuracy, and these transitions against plain crossfades.

## Step 7: demo mode and README
Replays a recorded session without a GPU, for free hosting. Clean mode is always on in the demo.
