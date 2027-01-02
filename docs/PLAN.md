# Plan: Feedback FM Lite

How it was built and why. "The owner" is the person it was built for, who listened and judged.

Goal: the same radio on a laptop RTX 3050 Ti (4GB), making songs faster than they play.

## Decisions

- **Its own folder, environment, ports (8020 and 8021), models and data.** It started as a copy of the full radio at `6a44214`. Fixes there have to be brought over by hand.
- **acestep.cpp instead of ACE-Step's own Python program.** It holds one part of the model at a time and needs no PyTorch.
- **The careful model (sft, Q5, 1.7GB), 32 steps,** as in the full radio. The half-and-half model (sftturbo50, Q8, 8 steps) takes over on a computer that can't keep up. It was the first choice, until both were measured.
- **Sound made in small pieces** (`--vae-chunk 256`): that last step took 5.7GB in the engine's usual setting and 2.1GB in this one, for a second or two more.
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

## Next to the full radio

The same six songs (trap, indie rock, R&B, metal, country, deep house; 101 to 136s, same words, arrangement and seed) made by the full radio and by Lite, on an RTX 3060 Ti.

| | Full | Careful | Quick, 8 steps | Quick, 16 steps |
|---|---|---|---|---|
| Words that Whisper recognises, average | 93% | 89% | 71% | 70% |
| the worst song | 89% | 82% | 53% | 52% |
| Accordion heard (0 to 1) | 0.08 | 0.11 | 0.02 | 0.01 |
| Saxophone heard | 0.15 | 0.09 | 0.22 | 0.23 |
| Banjo heard | 0.04 | 0.16 | 0.00 | 0.00 |
| Time per song, music only | see below | 18 to 25s | 9 to 10s | 10 to 18s |
| Most graphics memory | | 1.9GB | 2.2GB | 1.9GB |

- The first song takes about 15s longer. The full radio took 28 to 43s, once 63s, but that includes finding the singer, timing the words and listening for the instrument.
- All of them keep the tempo asked for. The key is often unclear in any version.
- Six songs are few, and none of this measures whether it sounds good. Nobody has compared them by ear yet.

## Still to do

1. Done on 2 January 2027: on a laptop RTX 3050 Ti (i5-11300H), the same 136s song took 91s with the careful model (47 music, 37 finding the singer, 8 timing the words) and 64s with the quick one (17, 37, 10), in about 2GB. That laptop cools badly and reached 88C with the careful model, so quick is the better choice there. Most of the quick model's time goes to the processor, so that is where there is still something to gain.
2. If music plus processor work takes too long there, make the next song while the last one is being measured, before giving up the careful model.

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
- **Setting up** happens in the window. Every download is pinned to one version and checked against its fingerprint, and goes on where it stopped. The music engine comes with the app; NVIDIA's library is downloaded from NVIDIA's own package.
- **Links** stay ordinary web addresses, so they work for everybody. On Windows the page also offers them to the app as `feedbackfm://join/<name>`. The app only accepts a name, and only opens it under trycloudflare.com. Any page can hand it a link, so a station that is shown in the window gets no microphone and none of the app's own controls.
- **Licences.** pedalboard, phonemizer and eSpeak are GPL, which would have bound the whole app. The sound of the voices is now made in `app/desk.py`, and pronunciation comes from Misaki's dictionaries. Of 214 words, 12 were misheard instead of 9, mostly "lo-fi", which has been fixed since.
- **The logo** waits in the middle while something loads, then glides to its place (`web/entrance.js`). The sections rise after it, one by one, on every page and view. The first drawing of a page can take a second, so that happens unseen while the logo waits. Otherwise everything just appears.
- **More Gemini keys** to get past the free limits: not done. Google counts per project and its terms forbid working around that. Everybody uses a key of their own, and the radio switches between two models that each have a limit.
- **Not there yet**: a signed installer (a certificate costs money, so Windows warns), updates by itself, and anything but Windows.

## Talking, settings and better lyrics

- **Better lyrics by default.** The quick Gemini model agrees to rhyme over several syllables and then doesn't, whatever the prompt says, so it isn't the songwriter any more. Three bigger models are, each with a small free limit of its own: one that is slow gets company after 18 seconds, one that is used up or overloaded is left alone for a while, and the quick model writes when none of them can. They plan the rhymes first (`plan`), which costs 5 to 25 seconds a song, before the graphics card starts on it. `SONG_MODEL` in `.env` chooses others.
- **Your words while you talk** come from Whisper on this computer, which looks at everything said so far about once every two seconds. The live voice only says what it heard after you have finished, so it can't do this. English only.
- **Hold or press once.** Holding sends when you let go. Pressing once listens until the next press, and then the words wait in the box. That way checking first needs no setting, though there is one.
- **Space plays and pauses**, as in every other player, and T talks. A button that was clicked isn't pressed again by the space bar; one that was reached with Tab is.
- **The settings have parts**: accessibility, sound, talking, shortcuts, taste, behind the scenes. The app's own (key, quality, files) stay on its first page, with a way there.
- **The volume** is drawn by `volume.js`: the song's colours along the tube, ribbons of light and shadow over them, and sparks or bubbles that depend on the genre. There is no speaker button: a double click or M mutes.
- **Leaving the room** (`web/hall.js`): going to the app's first page used to load another page, which ended the music. Now that page opens over the station, in a frame, and the player puts a door between the music and the listener: a low-pass at 430 Hz, a little more bass and a short, dull echo. Open, the door changes nothing in the sound. The two pages have different addresses, so they only send each other messages, and the first page lets itself be shown over the app's own station and public stations only. From a friend's station the music fades out instead, because that page comes from somebody else's computer and must never have the app's controls inside it.
