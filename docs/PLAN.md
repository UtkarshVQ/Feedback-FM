# Build plan

Stop after every step: explain the key decisions, say how to test it, commit.

## Rules that apply throughout
- Free services only: ACE-Step 1.5 2B turbo (local), Gemini Flash-Lite free tier, Kokoro on CPU. Mocks and the rule-based parser always work without keys or a GPU.
- ACE-Step runs as a separate process in its own folder and environment.
- One GPU job at a time. ACE-Step can't cancel a job, so outdated results are discarded and the newest revision goes first.
- Bind to localhost, keep keys server-side, delete old audio automatically.
- Songs are complete, sung, regular radio songs. Comedy is its own station (called "unhinged" in the code), and instrumentals play only when asked for.
- Lyrics avoid machine-sounding phrases: everyday situations, specific details, plain speech. `app/lyrics/cliches.txt` lists what to avoid, and Gemini's lyrics will be checked against it.
- Songs always flow into each other. No jingles, dings, reverb washes, silence or hard cuts.
- Song length follows the lyrics (`natural_length`), 60 to 150 seconds, so the band doesn't play on alone. The first song after a correction is about 75.
- The host is a person, not a text box: the RJ speaks, listens and reacts (see below).
- Drums can be turned down but not banned: the music model adds a beat whatever the prompt says.
- Never imitate real artists. Never mock real private people.

## The RJ
The listener can talk or type at any time, during a song or while the RJ is speaking, and the RJ answers out loud like a real radio host.

- **Hearing you:** hold a button (or the space bar) and talk. Speech is turned into text on this PC's CPU with a free local Whisper model, so nothing you say is uploaded except the resulting text, which goes to Gemini. Always-on listening can come later; it needs headphones or echo removal, or the RJ hears the songs.
- **Reacting:** as soon as you start talking, the music dips and the RJ stops mid-sentence. The RJ replies out loud, says what is about to change, then the music comes back up while the new song is made.
- **Two kinds of talking:** unprompted links between songs stay off the vocals. A direct reply to you may go over a dipped song, because waiting for a gap would feel like being ignored.
- **Two hosts, Rakim and Luna.** Each has their own voice. By default Rakim is dry, with good banter, and Luna is high-energy; either can be switched to the other style. The listener picks one, or both, who then banter with each other between songs. A host is a name, a voice and a style written into the prompt, so the second costs little extra. If time runs short, dry Rakim comes first.
- Rakim is also the name of a real rapper: ours never raps like him or refers to him.
- **Personality:** consistent opinions and running jokes. Remembers this session: what you asked for, what you liked, what you talked about. Plain chat gets a reply without changing the music.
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
- Mock music, LLM, lyrics and speech. Fallback tracks.

### Step 1b: changes after listening
- Vocal by default, longer songs, 30 genres. Each genre has its own style wording in `app/genres.py`, turned into the music model's prompt by `app/prompts.py`.
- Second listen: the new Leftovers was worse than the first. Short, vivid style wording won over longer versions.
- Third listen: comedy moved to its own station. Radio lyrics were rewritten to sound less machine-made. The original Leftovers is still the favourite, so it is the one the station plays. Longer versions that continued the recording sounded spliced and were dropped. Drum and bass gets its harsh highs turned down (`soften` in `app/audio.py`), and every song loses a faint 15kHz whistle the model adds.
- `step0/radio_songs.py` makes a full-length listening set with those prompts. The favourites become the fallback tracks, which are mostly instrumental today.
- Measured with the 0.6B LM: 75 seconds of music takes about 36 seconds to make, 120-150 seconds takes 43-51. Suggested timeouts: 100 and 150 seconds.

## Step 2: audio analysis and transitions
Done:
- `app/analysis.py` measures tempo, bar lines, key, loudness, silence and looping, with confidence for tempo and key.
- The music server separates the vocals from each finished song (about 3 seconds on the GPU) to find where the singing is. ACE-Step's own lyric timings stretch over intros and solos, so they are only used for which line is when, and tightened to the singing.
- `app/transitions.py` holds every transition rule and `app/glide.py` makes the sound. First tries (a reverb wash, a plain blend) were rejected by ear. Now every change is a **glide** of about 16 seconds: the singer drops out, both bands play the same beat while it moves from the old tempo to the new, the pitch bends so the keys meet, and the bass changes hands halfway.
- This needs each song without its singer, which the vocal separation gives for free. The server renders the glide ahead of time and players simply join three pieces.
- `scripts/preview_transitions.py` makes a listening page.

## Step 3: station engine
Done:
- `app/providers/acestep.py` talks to the music server. Jobs can't be cancelled, so one that runs too long is waited for before the next starts.
- `app/station.py` keeps three songs ready, five while paused. The server owns the clock, so every open page hears the same thing.
- A correction drops outdated songs, waits 1.5 seconds for more corrections, then makes a song of up to 75 seconds. The current song plays on until it is ready, then leaves at the next break in the singing (but no song plays for under 20 seconds). Dropped songs are kept for a while in case of an undo.
- Undo, skip, "more like this" and "keep this vibe". Otherwise tempo and key wander slightly from song to song.
- Second versions are made only when the buffer is full, and any correction goes first.
- Saved songs fill in whenever nothing is ready. Songs that are mostly silent, not sung, or stuck in a loop are thrown away.
- `data/log.jsonl` records everything; the page shows reply time, time to audible change, failures, dead air and cost.
- A plain page in `web/` plays it. The real interface is step 5.

## Step 4: real LLM, lyrics, and the RJ's voice and ears
Done:
- `app/providers/gemini.py`: one call turns a message into station changes, an action and the spoken reply. After a rate limit it rests for a minute and the parser takes over. It also writes the lyrics, which get one retry if they fail the checks, then a saved song is used.
- `app/safety.py` and `app/artists.py` check topics, lyrics and style descriptions whoever wrote them. "Something like X" becomes a genre and a sound; the name goes no further.
- `app/hosts.py`: Rakim and Luna. `app/providers/kokoro.py` speaks, `app/ears.py` listens, both on the CPU. Hold the button or the space bar to talk; talking interrupts the RJ.
- Pause, a visible line-up with remove, saved songs (`data/saved/`, never deleted automatically), and requests by name.
- Without Gemini the parser now also knows "keep tempo at 75", "keep it slow", vocoders, about 60 artists and wishes about the lyrics (which need Gemini to take effect).
- With no page open for a minute the station pauses itself, so it doesn't keep the GPU busy for nobody.

### After the first listen
- An ordinary player: play/pause, previous, next and a position bar. The listener's own moves are immediate with a short crossfade; asking for a song by name plays it at once.
- Between songs: a crossfade (default) or the AI blend. The blend was rebuilt on separated instruments: one drummer and one bass at a time, handed over halfway, while the other instruments overlap. **It may be removed** if it doesn't earn its place: `render` in `app/glide.py`, `plan` in `app/transitions.py`, `render_blend` in `app/station.py` and the page's menu.
- The RJs' voices moved from Kokoro (now the backup) to Chatterbox Turbo, on the CPU, which laughs, sighs and hesitates. `app/providers/voices.py` adds radio polish and pacing. A ready-made "mm-hm" covers the seconds before an answer; answers overtake talk segments being prepared.
- Every two or three songs there is a talk segment of 15 to 45 seconds over the outgoing band, written by Gemini as one small story, or a chat if both are on air.
- Google's own voices were tried: the free tier allows about 10 clips a day, so they can't carry a station.
- When Gemini is overloaded (503), a sister model is asked before falling back to the rules.

## Step 5: player and radio interface
A proper retro look for what step 4 made plainly, tuning dial with static (only while turning the dial, never between songs), now playing, lyrics, how each correction was understood, topic box, station type switch, clean mode, version A/B rating.

## Step 6: evaluation
- 40 test corrections (vague, contradictory); expected answers written or approved by the owner.
- Long-run test: dead air, failures, memory growth, disk use.
- Blind-rating page: request accuracy, and these transitions against plain crossfades.

## Step 7: demo mode and README
Replays a recorded session without a GPU, for free hosting. Clean mode is always on in the demo.
