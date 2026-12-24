# Build plan

Stop after every step: explain the key decisions, say how to test it, commit.

## Rules that apply throughout
- Free services only: ACE-Step 1.5 2B turbo (local), Gemini Flash-Lite free tier, Kokoro on CPU. Mocks and the rule-based parser always work without keys or a GPU.
- ACE-Step runs as a separate process in its own folder and environment.
- One GPU job at a time. ACE-Step can't cancel a job, so outdated results are discarded and the newest revision goes first.
- Bind to localhost, keep keys server-side, delete old audio automatically.
- Songs are complete, sung radio songs by default. Instrumentals only when asked for.
- Songs are 120-150 seconds, or 75 for the first one after a correction. Nothing under a minute.
- The host is a person, not a text box: the RJ speaks, listens and reacts (see below).
- Drums can be turned down but not banned: the music model adds a beat whatever the prompt says.
- Never imitate real artists. Never mock real private people.

## The RJ
The listener can talk or type at any time, during a song or while the RJ is speaking, and the RJ answers out loud like a real radio host.

- **Hearing you:** hold a button (or the space bar) and talk. Speech is turned into text on this PC's CPU with a free local Whisper model, so nothing you say is uploaded except the resulting text, which goes to Gemini. Always-on listening can come later; it needs headphones or echo removal, or the RJ hears the songs.
- **Reacting:** as soon as you start talking, the music dips and the RJ stops mid-sentence. The RJ replies out loud, says what is about to change, then the music comes back up while the new song is made.
- **Two kinds of talking:** unprompted links between songs stay off the vocals. A direct reply to you may go over a dipped song, because waiting for a gap would feel like being ignored.
- **Personality:** one consistent character with a name, a voice and opinions. Remembers this session: what you asked for, what you liked, what you talked about. Plain chat gets a reply without changing the music.
- **One Gemini call per message** returns both the station changes and the spoken reply, to stay quick and inside the free limits. Without Gemini, the rule parser and stock lines still answer, in the same voice.
- **Measured:** time from when you stop talking to the RJ's first word, separately from the time until the music changes.

## Step 0: prove the music works
10 instrumental clips and 5 vocal songs at 45, 90 and 120 seconds, with the 0.6B LM and with DiT only. Report time, peak VRAM and failures, then stop for listening.

Done: 30 of 30 clips worked. See [step0/REPORT.md](../step0/REPORT.md). 

After listening:
- Instrumentals use DiT only, vocal songs use the 0.6B LM. One server does both.
- The LM looped four beats for a whole ambient song, another reason to keep it off instrumentals. Step 2 should flag songs that loop.
- "No drums" in the prompt still gave percussion. Decided to leave it: drums are fine everywhere.
- The favourite joke was "Who Ate My Leftovers": short, deadpan, played straight, with a twist in the last line. The longer pile-ups of silly things were "a bit meh". Gemini's lyric instructions should aim for the first kind.

## Step 1: models, mocks and saved audio
- Station state: genre, BPM, key, mood, instruments, exclusions, plus station type (instrumental, vocal, unhinged; default vocal), topics and clean mode.
- Mock music, LLM, lyrics and speech. Fallback tracks and jingles.

### Step 1b: changes after listening
- Vocal by default, longer songs, 30 genres. Each genre has its own style wording in `app/genres.py`, turned into the music model's prompt by `app/prompts.py`.
- Vocal stations play straight radio songs; unhinged stations play the comedy ones.
- `step0/radio_songs.py` makes a full-length listening set with those prompts. The favourites become the fallback tracks, which are mostly instrumental today.
- Measured with the 0.6B LM: 75 seconds of music takes about 36 seconds to make, 120-150 seconds takes 43-51. Suggested timeouts: 100 and 150 seconds.

## Step 2: audio analysis and transitions
- Estimate BPM and key from the audio with confidence scores. Trim silence, normalise loudness.
- Find where the vocals are: intro, outro and instrumental gaps, with a confidence score.
- All transition rules in one readable, editable file:
  - small change, compatible tempo and key: beat-aligned crossfade
  - big change or low confidence: static, a jingle or the DJ
  - songs with vocals: blend only in intros, outros or instrumental gaps; if none is found with confidence, let the song end and use static or a jingle
  - the RJ never talks over vocals, except to answer the listener directly, with the song dipped

## Step 3: station engine
- ACE-Step adapter: DiT only for instrumentals, LM for vocals.
- Two songs buffered. Corrections sent close together are combined. First song after a correction is 75 seconds, then 120-150.
- Timeouts come from the step 0 results.
- Undo, "more like this" and "keep this vibe".
- Two versions of a song only when the buffer is healthy; any correction takes priority over the second version.
- Metrics: RJ reply time and audible change time measured separately, plus buffer, failures, cost.

## Step 4: real LLM, lyrics, and the RJ's voice and ears
- Gemini turns messages into station changes plus a spoken reply; rate limits fall back to the parser.
- Gemini writes original lyrics: verse and chorus tags, a strong hook, length matched to the song. Straight songs for vocal stations; comedy with a running joke for unhinged ones. If it is rate limited, use a saved set of original lyrics.
- Listener topic suggestions go through the same safety check as lyrics.
- Safety check on topics, lyrics and style prompts: no real artists as a style ("sounds like X" becomes a description of the genre), no jokes about real private people. Clean mode also blocks swearing and adult themes.
- Kokoro gives the RJ a voice, on CPU. Whisper gives the RJ ears, also on CPU.
- Listen to a few RJ voices and pick one.

## Step 5: player and radio interface
Hold-to-talk and text box, music dipping and interrupting the RJ, tuning dial with static, now playing, lyrics, how each correction was understood, topic box, station type switch, clean mode, version A/B rating.

## Step 6: evaluation
- 40 test corrections (vague, contradictory); expected answers written or approved by the owner.
- Long-run test: dead air, failures, memory growth, disk use.
- Blind-rating page: request accuracy, and these transitions against plain crossfades.

## Step 7: demo mode and README
Replays a recorded session without a GPU, for free hosting. Clean mode is always on in the demo.
