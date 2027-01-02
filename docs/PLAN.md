# Build plan

How the radio was built, step by step, with every decision, measurement and dead end. Later parts overrule earlier ones. "The owner" is the person it was built for, who listened and judged.

## Rules that apply throughout
- Free services only: ACE-Step 1.5 (local), Gemini free tier, Chatterbox and Kokoro on CPU. Mocks and the rule-based parser always work without keys or a GPU.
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

- **Hearing you and answering:** hold a button (or the space bar) and talk. The sound goes straight to Gemini Live, which listens and speaks as one model, changes the station by calling a function, and starts answering in one to two seconds. Free with the same key. Without it (or with `LIVE=off`), the older chain steps in: Whisper on this PC, Gemini text, Chatterbox voices.
- **Reacting:** as soon as you start talking, the music dips and the RJ stops mid-sentence. The RJ replies out loud, says what is about to change, then the music comes back up while the new song is made.
- **Two kinds of talking:** unprompted links between songs stay off the vocals. A direct reply to you may go over a dipped song, because waiting for a gap would feel like being ignored.
- **Two hosts, Rakim and Luna.** Each has their own voice. By default Rakim is dry, with good banter, and Luna is high-energy; either can be switched to the other style. The listener picks one, or both, who then banter with each other between songs. A host is a name, a voice and a style written into the prompt, so the second costs little extra. If time runs short, dry Rakim comes first.
- Rakim is also the name of a real rapper: ours never raps like him or refers to him.
- **Personality:** consistent opinions and running jokes. Remembers this session: what you asked for, what you liked, what you talked about. Plain chat gets a reply without changing the music.
- **Without the live voice,** one Gemini call per message returns both the station changes and the spoken reply, and without Gemini at all the rule parser and stock lines still answer.
- **Measured:** time from when you stop talking to the RJ's first word, separately from the time until the music changes.

## Step 0: prove the music works
10 instrumental clips and 5 vocal songs at 45, 90 and 120 seconds, with the 0.6B LM and with DiT only. Report time, peak VRAM and failures, then stop for listening.

Done: 30 of 30 clips worked. See [STEP0.md](STEP0.md). 

After listening:
- Instrumentals use DiT only, vocal songs use the 0.6B LM. One server does both. (Until step 7: see [Instruments](#instruments).)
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
- A full-length listening set was made with those prompts. The favourites became the fallback tracks.
- Measured with the 0.6B LM: 75 seconds of music takes about 36 seconds to make, 120-150 seconds takes 43-51. Suggested timeouts: 100 and 150 seconds.

## Step 2: audio analysis and transitions
Done:
- `app/analysis.py` measures tempo, bar lines, key, loudness, silence and looping, with confidence for tempo and key.
- The music server separates the vocals from each finished song (about 3 seconds on the GPU) to find where the singing is. ACE-Step's own lyric timings stretch over intros and solos, so they are only used for which line is when, and tightened to the singing.
- `app/transitions.py` holds every transition rule and `app/glide.py` made the sound. First tries (a reverb wash, a plain blend) were rejected by ear. Then every change was a **glide** of about 16 seconds: the singer drops out, both bands play the same beat while it moves from the old tempo to the new, the pitch bends so the keys meet, and the bass changes hands halfway.
- This needs each song without its singer, which the vocal separation gives for free. The server renders the glide ahead of time and players simply join three pieces.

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
- Between songs: a crossfade. (An AI blend of both bands was built twice and rejected by ear both times, then removed.)
- The RJs' voices moved from Kokoro (now the backup) to Chatterbox Turbo, on the CPU, which laughs, sighs and hesitates. `app/providers/voices.py` adds radio polish and pacing. A ready-made "mm-hm" covers the seconds before an answer; answers overtake talk segments being prepared.
- Every two or three songs there is a talk segment of 15 to 45 seconds over the outgoing band, written by Gemini as one small story, or a chat if both are on air.
- Google's own voices were tried: the free tier allows about 10 clips a day, so they can't carry a station.
- When Gemini is overloaded (503), a sister model is asked before falling back to the rules.

### After the second listen
- **Voices:** `app/providers/live.py` (Gemini Live, `gemini-4-live`, spare `gemini-live-1`). Every exchange is its own connection that starts from what the station knows, opened when the button goes down. Two hosts are two voices that are told what the other said. The free limit is per minute (65,000 tokens, an exchange uses about 2,000); after hitting it the older voices step in for 40 seconds.
- **Keeping promises:** the RJ is told exactly when a change will be heard and says so: the next song, or one other song first. A song in the old style that was already agreed is called off. When the song that was asked for is ready, the RJ introduces it in a few words, prepared while it is being made. If nothing changed, the RJ is told that too.
- The AI blend is gone. The crossfade goes from off to 12 seconds.

## Step 5: player and radio interface
Done:
- `web/`: a dark, warm page of cards. The dial is a lit strip of genres under a fixed needle, with static only while it turns. The position bar is the song's own shape, and lyrics follow the singing.
- Each message shows how it was understood and when it will be heard.
- Station type, topics, clean mode, two takes to compare, saved songs, and who is on air, in which manner and voice (with samples).
- The page's own controls go through the same checks as the RJ, without a word from them.

### After the third listen
- Cover art is gone: it said nothing about the song. Clicking the lyrics opens all of them over the whole window (`web/words.js`), following the singing; clicking a line goes there.
- **Own stations** (`web/design.js`, `app/stations.py`): the whole station can be set at once, saved, and found on the dial. Two new parts: `lead`, the instrument in front, and `singer`.
- **Instruments, measured:** in odd line-ups of three, about 8 of 24 chosen instruments could be heard; listing them first in the prompt was no better. One lead instrument, named first and twice, stood out in 40-50% of songs (17% by chance). The page says so and marks the least reliable ones.
- **The RJ** can be on, in writing only, or off. In the last two, speech is turned into text on this computer, nobody talks between songs, and nothing is prepared for it.
- **Voices:** tone and accent are chosen separately. An accent is built into a voice and can't be changed by asking, so each tone is five voices picked by measuring how alike they sound.

## Step 6: evaluation
Built:
- `evaluation/corrections.py`: 40 vague, contradictory, many-part and easily misread messages with what should happen, for the owner to approve. `run_corrections.py` scores the live voice, written Gemini and the backup rules: see [CORRECTIONS.md](../evaluation/CORRECTIONS.md).
- `evaluation/long_run.py`: a pretend listener asks, skips, pauses and changes the RJ while silence, failures, memory and disk are measured: see [LONG_RUN.md](../evaluation/LONG_RUN.md). The time to the RJ's first word and the time until a change is heard are measured separately.
- `evaluation/make_pairs.py` and `/blind.html`: 12 requests, each as a song made with it and one without. The listener says which is which, and finds out at the end. (Comparing transitions was dropped with the AI blend.)

Found and fixed:
- A closed connection to the music server lost a finished song now and then ("ReadError" in the log).
- Written Gemini said it would change things without changing them. It now lists every wish first, and anything it listed but forgot to fill in still counts: 37 of 40 instead of 31, for about a second more.
- About one lyric in nine came back unreadable, and a stock one was sung instead. It is now asked for once more.
- The backup rules now follow "no wait", "forget the trucks" and "put it back how it was".

### After the first blind test
The owner found 5 of 12, and mostly couldn't hear a difference. That was the music, not the ears: a sound classifier heard the same things missing.

- **A better model for this:** see [Instruments](#instruments).
- **Songs vary.** The first song is different every time, and within a station each song gets its own kind of every instrument, a guest, a voice, a texture, and a small step in tempo and key (`app/arrange.py`). A chosen instrument means that family of sounds, not one sound.
- **Thumbs** (`app/taste.py`) weigh those choices, and one in five ignores them so the radio can still surprise. "For you" picks the genre too.
- **A tempo far from the genre's own** is also said in words, because the model may play "much faster" at half time.
- **The player stays in reach** as a bar at the bottom, with a small prompt box that opens the full one. With the RJ off or in writing, prompting leaves the volume alone (measured).
- **The 40 messages are checked more strictly.** The old checks passed answers that did nothing or did the wrong thing. Promises the live voice makes without acting on them are now carried out (`app/promises.py`).
- **The blind test** plays both songs in step, so one click switches between them, and "It's in neither" is an answer.

## Instruments
The music model treats an instrument as a hint. What was measured, with a classifier trained on AudioSet that agreed with the owner's ears on the first blind test:

| 45-second sung songs, six instruments, two takes each | Heard |
|---|---|
| A sentence saying what the instrument plays | 5 of 12 |
| The same, plus `[Intro - accordion]` and `[Accordion Solo]` in the lyrics | 8 of 12 |
| The same, with a shorter description that starts with the instrument | 10 of 12 |
| As built: that, with the moods, tempo words and two companions back | 9 of 12 |

- **It is luck, too.** The same words gave a clear banjo in one song and none in the next. So the music server listens to every song built around an instrument (`music_server/listen.py`), and if it isn't there, one more take is made and the better one is kept.
- **The model** is now ACE-Step's SFT version without the planner. In ten songs against the turbo model with it, the singing was equally clear (84% of words recognised for both), the instrument scored higher in seven, and a minute of music took about 17 seconds instead of 27 to 54. Two minutes take about 37.
- **The solo needs 12 extra seconds,** or the words are squeezed: without them, words recognised fell from 69% to 53%. With them, songs with a solo reached 83% and the same songs without one 90%.
- **The second blind test's songs,** request against no request: saxophone 0.300 and 0.001, accordion 0.154 and 0.001, banjo 0.094 and 0, trumpet 0.083 and 0.001, strings 0.011 and 0.007 (too faint to count).
- **The owner's ears:** 9 of 12, up from 5. All three lead instruments and the trumpet were heard. Missed: strings, "darker and moodier" and "gentle and dreamy", which the classifier also found faint.
- **Limits.** These are small samples, and 0.03 as the line for "heard" was set by judgement. Only 13 instruments can be checked; others get the solo but no second take.

**Every instrument in the picker,** in front, single takes in two songs of different genres (trumpet: four). Heard here means above 0.02 and clearer than in nine out of ten songs that didn't ask for it. Overall 14 of 36, against 7 of 35 with 30-second songs and the first prompt.
- Both times: flute, harmonica, banjo, accordion.
- Half the time: trumpet (yes in jazz and reggae, no in funk and pop), saxophone, brass, organ, electric piano.
- Neither: strings, horns, upright bass, pedal steel, synth pads, tuba, clavinet, vocoder. The page marks these and the organ as hit or miss. The classifier is a poor judge of the last three.

### After the second blind test
- The page is one screen, after the owner's concept pictures. On a PC: dial on top, RJ, words and prompt on the left, station and queue on the right, player along the bottom. On a phone the same parts sit behind three tabs, so nothing hides below a scroll. The bar that used to slide in is gone, because the player never leaves.
- The lyrics are a plain panel that closes with a click outside it. (A version styled after the dial was tried and felt overdesigned.)
- Dark and light, in the settings. Every colour comes from the two lists at the top of `web/style.css`.
- No emojis anywhere.
- Listening along with others was considered and left out: the radio only answers to this computer, and opening it to others would need a guest mode and a tunnel.
- Each RJ has a panel of their own for manner, voice and accent.

## Step 7: demo mode and README
Done:
- `scripts/record_demo.py` records an evening with the real station: eight requests, the live RJ's answers, and the songs that came of them. `scripts/build_demo.py` puts that together with the real player into `dist/`, a folder of plain files.
- `demo/demo.js` stands in for the server inside the browser, so there is one player to maintain and no key or graphics card is needed. Clean mode is always on.
- The recorder refuses stock lyrics, and chats that name the wrong song or a button the demo doesn't have.
- Found while recording: Gemini's free limit is 500 requests a day for the main model, and the radio then sang stock lyrics until it reset. Now its sister model, which has a limit of its own, takes over.
- A request that wasn't recorded gets an honest answer: this is a recording.
- The README covers setup, use, what leaves the computer, hosting the demo and licences.

### Feedback FM
The owner found the page drab and too close to a stock chat app, the dial a gimmick, the lyrics window in the way, and the RJs obsessed with coffee.

- **Name:** Feedback FM. You talk back to the radio, and it changes.
- **Colour comes from the music.** Every genre has two hues (`web/colours.js`), and all colours are worked out from those of the song that's playing. Surfaces stay a cool near-black, because dark reds and oranges turn brown. The ink on them is checked in both looks.
- **The stage** (`web/words.js`, `web/echo.js`): the lyrics sit on a block of full colour, over a ring drawn by the sound whose echoes drift outwards. It is one 520-pixel canvas at 30 frames a second, so it leaves the graphics card to the music model. Opened, the stage grows inside its own column: the station, the queue, the prompt and the player all stay in sight.
- **Stations instead of a dial** (`web/stations.js`): one press tunes in. A button shows its colours, tempo and mood, the listener's own come first, and "New station" and "All stations" are always at the ends. The tuning noise went with the dial.
- **The RJs' lives** (`app/hosts.py`): Rakim's grudge against a coffee machine was in every request to Gemini, so it was in most answers. Each host now has twelve things going on, dealt out two at a time, and talk breaks start from one of thirty subjects. Fifteen test answers: none about coffee. Songs are asked to leave it alone too.
- **Tidied up:** the step 0 scripts and the one-off tools that built `assets/` are gone from the folder and remain in the git history.

### The mixer
The owner found a list of genres no better than typing one, and asked for a shape with a dot to drag between them.

- **The shape** (`web/pad.js`, `web/stations.js`) has 3 to 12 corners, chosen by the listener. Closeness counts by the cube, up to three genres count, and anything under 15% is dropped. The middle is "For you". The same shape mixes instruments. The strip of station buttons is gone.
- **What a mix is** (`app/blend.py`): one genre of its own, with a tempo in between (at half or double time when they are far apart), players from both, and the second one's drums.
- **Does the music follow?** Four even mixes, two songs each, placed between the pure genres by the instrument listener's features (0 is the first genre, 1 the second): country and techno 0.54 and 0.48, jazz and trap 0.92 and 0.35, reggae and drum and bass -0.05 and 0.52, metal and disco 0.00 and 0.09. Three wordings gave much the same. The genre named first mattered: with disco first, metal and disco came to 0.41 and 0.29. Few songs and a rough measure, but one song clearly can't be trusted to land halfway.
- **So the genres take turns** at the front, as often as the dot says (`led`). The balance holds over several songs, and each song still borrows from the others.
- **The instrument mixer** brings its instruments into the band and makes the largest the star from 45% up. The shares are not volumes: the music model has no such control.
- **The background** (`web/echo.js`) moves in six ways: rings for rap and R&B, cracks for metal and rock, bubbles for pop, disco and funk, a tunnel for electronic music, strings for jazz, country and folk, mist for ambient and orchestral.
- **The turbo model** was deleted. `music_server/launch.py` leaves it out of ACE-Step's startup check, which would otherwise download it again.

### The mixer, second try
The owner couldn't combine genres that weren't neighbours, couldn't hit the percentages they wanted, and used up a song with every small adjustment. They also reported songs with haywire timing, crammed words, changes that cut a song off, and an RJ whose voice wobbled.

- **The mixer** (`web/ring.js`, `web/stations.js`): any five genres or instruments, each with a slider and a number to type. A black disc shows the mix as ink running in from the rim, in one colour per genre. It is a draft until **Tune in** is pressed.
- **A song leans on two genres at most** (`led`). They are drawn by the percentages, so the mix holds over several songs.
- **A mix without a drummer** was a real fault: with many small shares, 9% of three-genre mixes and half of five-genre ones lost their drums although every genre in them has some. Drums and a bass are now kept if most of the mix has them.
- **Does a third genre upset the beat?** No. Twelve pairs of one-minute songs, with the same wish, words and seed, one with three genres and one with two: the beat was steady 99% of the time in both groups, and no song fell below 94%. Nine saved songs came to 98%. So the haywire timing the owner heard in "Brass And Rust" is **not explained**, and that song's file is gone. The two-genre rule stays because it keeps a song closer to what was asked, not as a cure.
- **Crammed words:** in "Black Glass" the words ran out at 1:23 of 1:58. The last lines were timed at a third of a second each, and half a minute of made-up singing followed. `lost_words` finds that, and the song is made once more with less music to fill. In 17 saved songs it fired for that one only: six crammed lines and 49 seconds stretched, against at most three and 20 in the others. One bad example is little to set a line by.
- **No song is cut short any more.** A change waits for the end of the song. The page and the RJ say when it is ready, and one press plays it at once. Until then, saved songs of the same or a related genre play (`KIN` in `app/library.py`).
- **The wobbling RJ** was probably the backup voice: the log shows the live voice's free limit ran out two minutes before "Brass And Rust" was made. A talk break now waits up to two songs for the live voice before using the other one. The player had a fault of its own as well: the live voice comes in small pieces, and converting each one to the sound card's rate left a seam at every join, noise 38 dB below a test tone. Played at the voice's own rate there is none. The music also has a longer buffer now, in case a busy computer made it stutter; that part is a precaution, not something that was measured.
- **Under the RJ** the song plays on from where it is, muffled. When it runs out it continues from the bar that fits best, judged by the bar before it and by how the sound changes at the join. In 17 saved songs, joins rougher than nine out of ten of the song's own bar lines went from 17 of 35 to 7 of 27, and by the notes on either side, which the choice doesn't look at, from 8 to 3. Most of the rest are songs whose last bar really is an ending.
- **Splashes** (`web/echo.js`): a colour for every instrument in the song and one for the singer. The instrument listener says roughly when each can be heard, and the sound in that instrument's range sets off the splash. It is a picture, not a measurement: the listener is vague about drums, basses and guitars. `scripts/find_parts.py` adds this to songs saved earlier.
- **Two versions to choose from** are now under Calibration in the settings, and off.

### Colours that mix, and a mixer that fills
The owner found the splashes blotchy, the black middle of the disc odd, and wanted each genre set by itself and then compared.

- **The stage** no longer has splashes. Each instrument and the singer pulls the background's own colours towards theirs while they can be heard, some more than others (`PULL` in `web/echo.js`), and the results mix as light does. The page behind it takes a little of that too. It costs the browser no more than the splashes did. Lightness never changes, so the words stay readable.
- **The circle** has an equal piece for each genre that fills from the middle as its slider goes up. The levels don't move each other: a percentage is a level's share of them all, and under 4% counts as nothing. Typing a percentage finds the level that comes to it. The centre shows the colour of the mix.

### The disc is back, and more genres
The owner preferred the look of the black disc, wanted instruments to colour the stage more and from its edges, niche genres, presets, and patterns that aren't stretched when the lyrics open.

- **The disc** looks as it did, with the sliders of the round after it. A stretch of rim is as wide as its share, its ink gets further the higher its level, and the middle has the colour of the whole mix. The ink is thick: the rim follows the hand at once, the ink further in comes after and settles, and then nothing is drawn any more. It can always be dragged, with no edit mode: nothing goes on air before **Tune in** anyway.
- **The stage** is a small picture of 64 dots across, each its own mixture, which the browser stretches and smooths. Every instrument has a place on the edge. Lightness is the same everywhere: white on it has a contrast of at least 4.9 in any colour.
- **The patterns** are measured by the stage's shorter side. A larger stage gets more rings, bolts, strings or clouds.
- **More genres** (`app/own.py`, `assets/styles.json`): ACE-Step ships 178,571 descriptions of the music it was trained on. `scripts/build_styles.py` counts the separate styles in them, keeps those in at least ten, merges spellings and leaves out words that aren't styles, such as moods and nationalities. That makes about 1,300 genres, and 32 instruments mentioned at least eight times. This shows that the model has met them, **not that it plays them well**: nobody has listened to them yet. Instruments are hardly ever named in those descriptions, so they are the weaker half.
- **A new genre** needs a tempo, key, band, sound and voice. Gemini describes it once and `described` checks the answer. Taking one off the mixer only hides it, because old songs and stations may still need it.
- **Crossfade** is a small switch under the volume, and its slider shows only while it is on.

### Going live, with requests
The owner wanted others to tune in and send requests, summed up by an AI, approved by hand or automatically, and safe from manipulation.

- **A server of their own** (`app/broadcast.py`), on a random local port, only while live. It has the page, the sounds it has told them about, and a socket that takes one kind of message. The controls aren't blocked there, they don't exist. What listeners are told is picked field by field, so something new in the station's state isn't shared by accident.
- **The link** is a Cloudflare quick tunnel (`app/tunnel.py`), with a fixed version of their program that is checked before use. A new link doesn't exist for its first 15 to 60 seconds, and whoever asks too early is told so for another minute, even by public name servers. So the radio asks the servers the name comes from, and shows the link once it works.
- **Requests** (`app/callers.py`) are read one at a time by a Gemini call with no tools and no knowledge of the station, which fills in a form. Code checks the form against the lists, counts, and writes the summary. An AI summary of all requests together would let one of them speak for the rest. So the worst a clever request can do is choose a genre.
- **The topic** is the one free field: up to seven plain words that the listener used. It goes on air automatically only if Gemini saw nothing wrong with it. When rules had to read it instead, it waits for the owner.
- **Limits**: one vote per listener and three per address, a request every 20 seconds, 40 listeners. Gemini reads at most 6 requests a minute and 40 an hour, because the RJ and the songwriter share its free limit. Rules read the rest.
- **Checked** over a real link: page, socket, song and request. Of 13 odd requests to the real Gemini, the five that gave orders, advertised or insulted came back empty, as did the one that named a person. Two got no answer from Gemini, which is when the rules take over.

### Not built: humming
ACE-Step's cover mode keeps the melody of a recording and changes the style and the words. It is made for finished songs, and nothing found shows it working with a bare hum. It needs a listening test with real hums first.

### Smaller computers
Not tried here. ACE-Step has a setting for 4GB cards: the turbo model, no planner, INT8, moved in and out of memory, songs of up to 3 minutes. We left turbo because it needed the planner to follow the description. In a browser, others have it running with a download of about 8GB.

## No lyrics twice

The owner noticed the same lyrics in different genres. The log agreed: of 436 songs, about a third used one of the 11 stock lyrics, some 16 times. That happened whenever Gemini was overloaded, slow or offline. Gemini also repeated itself: "Floorboards" was written eight times.

- `app/songbook.py` remembers every song made, across restarts, in `data/songbook.json`. A song with a title that was used, or three whole lines in common with an earlier one, is never made. Songs from before it are known by their titles, from the log.
- Gemini is told the last 60 titles and gets a person, a thing and a turn to start from, out of 20,000 combinations instead of 20. In a test it still wrote "Clean Sheet" twice in nine songs, so the check stays. A repeat goes back once.
- With enough songs waiting, Gemini writes up to six spare lyrics. They are sung, once each, when it is unavailable. Then come stock lyrics, once each ever. When those are gone too, saved songs play until Gemini is back; without a key, the band plays instrumentals.
- When the main model is too slow, the second one is asked. Words also wait for the music model to load, instead of being written again every three seconds.
- "Carry Me Over (Late Mix)" had the words of "Carry Me Over", so it no longer comes with the radio.
- Two versions of one song in calibration still share their words, on purpose. So do copies the listener keeps.

## Songs like that one, and listening together

The owner asked for songs like "Dead Battery" (trap, 144 BPM), and got lo-fi. The log showed why: the RJ's only way to say "like a song" was "more like the one that's playing". So it gave "Deep End" and "Dust on the Needle" a thumbs-up nobody gave, and moved the station to lo-fi.

- **A song to go by** is its own field now (`like_song`), and `titles.py` checks the listener's words for it as well, whoever read the message. The station takes that song's settings, and its band for the first song. Kept songs save both from now on; older ones have genre, tempo, key, mood and instruments. One undo takes it all back, and no thumb is given.
- **The RJ owns up**: if it says it will change something and nothing changed, it asks instead.
- **Gemini's second model** is asked after 40% of the time limit instead of after a failure. The first good answer wins.
- **Checked** with seven messages, three of them the owner's own: the real Gemini got all seven right. Without Gemini, "don't play anything like X" isn't understood, and the RJ says so.
- **Listen together** is the same small server as the station's, with four more messages: a name, add, take out one's own, and vote to skip. Each names a song by a code, never a file. A guest can have 5 songs waiting, all guests 30. On a station those messages do nothing.
- **Dragging** (`web/drag.js`) works with a mouse, a finger and the arrow keys. A song that arrives while you drag goes to the end.

## The app

The owner wanted something people install and open, instead of folders and commands, with links that work in a browser or in the app.

- **The window** is Microsoft's WebView2 (through pywebview), which Windows already has. The radio is still the same page and server, started as a program of its own, so a crash there never takes the window along. Closing the window ends everything it started, and asks first if people are listening along.
- **Two folders.** The program goes in `%LOCALAPPDATA%\Programs`, songs and models in a folder of their own, so a new version never touches them. The installer is for one person and needs no administrator. From the code, everything stays in the project's folder.
- **Setting up** happens in the window. Every download is pinned to one version and checked against its fingerprint, and goes on where it stopped. ACE-Step gets its own Python there, and nothing else on the computer changes.
- **Links** stay ordinary web addresses, so they work for everybody. On Windows the page also offers them to the app as `feedbackfm://join/<name>`. The app only accepts a name, and only opens it under trycloudflare.com. Any page can hand it a link, so a station that is shown in the window gets no microphone and none of the app's own controls.
- **Licences.** pedalboard, phonemizer and eSpeak are GPL, which would have bound the whole app. The sound of the voices is now made in `app/desk.py`, and pronunciation comes from Misaki's dictionaries. Of 214 words, 12 were misheard instead of 9, mostly "lo-fi", which has been fixed since.
- **The logo** waits in the middle while something loads, then glides to its place (`web/entrance.js`). The sections rise after it, one by one, on every page and view. The first drawing of a page can take a second, so that happens unseen while the logo waits. Otherwise everything just appears.
- **More Gemini keys** to get past the free limits: not done. Google counts per project and its terms forbid working around that. Everybody uses a key of their own, and the radio switches between two models that each have a limit.
- **Not there yet**: a signed installer (a certificate costs money, so Windows warns), updates by itself, and anything but Windows.

## A Discord bot

The owner asked for the station in Discord calls, from the link a host shares, without the bot listening to anybody.

- **It is a listener, not part of the radio.** It opens the link like a browser does, so it can run anywhere, and each server can play another station.
- **It mixes the sound itself**, as Discord wants one stream. Against a mock station over a real link, songs stayed within 0.03 seconds of the station after a change, and within 0.4 after joining and pausing. Past 1.5 it corrects itself.
- **In this repository**, because it speaks the listeners' language: when that changes, both should.
- **Links are typed by strangers**, so only names under trycloudflare.com open, and redirects are refused.
- **The buttons** needed the radio's help, since listeners can't control it. Each time the host goes live there is also a second link with a random code, for Discord. Whoever has it may pause, go back, skip and use the thumbs, and nothing else. Every press names the song it was meant for, so two people skipping at once skip one song. The ordinary link stays as it was.
- **In the app** (`desktop/bot.py`) it is a program of its own, like the radio, so neither can take the other along. The only thing it asks for is the token, which is checked with Discord, kept in a file of its own and never shown again. Since the bot sits next to the station, `/play` needs no link there. Lite has a copy of `discord-bot/bot`: when one changes, copy it to the other.
- **Its switch is in the Go live panel as well**, since that is where its link is copied. The bot still belongs to the app: the radio only passes the press on, and only for the owner.
- **Everyone on the server may skip**, as the owner asked. The first version had a vote.
- **Not possible**: private and group calls, which Discord doesn't open to bots.

## Talking, settings and better lyrics

- **Better lyrics by default.** The quick Gemini model agrees to rhyme over several syllables and then doesn't, whatever the prompt says, so it isn't the songwriter any more. Three bigger models are, each with a small free limit of its own: one that is slow gets company after 18 seconds, one that is used up or overloaded is left alone for a while, and the quick model writes when none of them can. They plan the rhymes first (`plan`), which costs 5 to 25 seconds a song, before the graphics card starts on it. `SONG_MODEL` in `.env` chooses others.
- **Your words while you talk** come from Whisper on this computer, which looks at everything said so far about once every two seconds. The live voice only says what it heard after you have finished, so it can't do this. English only.
- **Hold or press once.** Holding sends when you let go. Pressing once listens until the next press, and then the words wait in the box. That way checking first needs no setting, though there is one.
- **Space plays and pauses**, as in every other player, and T talks. A button that was clicked isn't pressed again by the space bar; one that was reached with Tab is.
- **The settings have parts**: accessibility, sound, talking, shortcuts, taste, behind the scenes. The app's own (key, quality, files) stay on its first page, with a way there.
- **The volume** is drawn by `volume.js`: the song's colours along the tube, ribbons of light and shadow over them, and sparks or bubbles that depend on the genre. There is no speaker button: a double click or M mutes.
- **Leaving the room** (`web/hall.js`): going to the app's first page used to load another page, which ended the music. Now that page opens over the station, in a frame, and the player puts a door between the music and the listener: a low-pass at 430 Hz, a little more bass and a short, dull echo. Open, the door changes nothing in the sound. The two pages have different addresses, so they only send each other messages, and the first page lets itself be shown over the app's own station and public stations only. From a friend's station the music fades out instead, because that page comes from somebody else's computer and must never have the app's controls inside it.
