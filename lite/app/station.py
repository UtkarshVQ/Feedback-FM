"""The station: keeps songs ready, plays them back to back, and reacts to the listener.

Two loops share one GPU-bound queue:
  _produce  makes the next songs, one at a time, for the newest version of the station
  _play     decides what plays when. It owns the clock; players just follow along

A correction never stops the music. The current song carries on until the first song
with the new sound is ready, then we leave it at the next break in the singing.

Songs are joined by a crossfade, which players do themselves, or every two or three songs
by a talk segment: the band carries on quietly under the RJs. The first song after a
correction gets a few words of its own. All of that is prepared in the background.

The listener's own next, back and seek are immediate, with a short crossfade.
Pausing stops the station's own time, not the making of songs.
"""

import asyncio
import base64
import json
import math
import random
import re
import shutil
import time
import uuid
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Literal

import soundfile as sf

from . import blend, config, hosts, languages
from .analysis import LyricLine, SongAnalysis, analyse, lost_words
from .arrange import allowed, arrange, names_in, settle_genre, vary
from .artists import without_artists
from .audio import RATE, soften
from .bed import bed
from .genres import ALWAYS_AROUND, FOR_YOU
from .library import Library, SavedTrack
from .lyrics import fit, natural_length
from .models import Arrangement, Context, DjEvent, GeneratedSong, Interpretation, Line, Lyrics, SongRequest, StatePatch, StationState, StationType
from .own import Own
from .providers.base import NotReady, ProviderError
from .providers.gemini import read_meaning
from .providers.live import RATE as VOICE_RATE
from .providers.live import Clip, Talk, tidy
from .providers.mock_language import MockLanguage
from .promises import promised
from .safety import problem
from .state import MAX_INSTRUMENTS, MAX_LYRIC_STYLE, MAX_MOODS, MAX_TOPICS, apply_patch, describe
from .songbook import SPARES, Songbook, plain_title
from .stations import Stations
from .providers.voices import plain
from .taste import Taste, tempo
from .titles import match_title, only_compared, song_to_match, song_to_play
from .transitions import FADE_S, LONGEST_FADE_S, Transition, last_exit, plan_fade, plan_talk

FRIEND: ContextVar[tuple[str, str] | None] = ContextVar("friend", default=None)  # who is asking, as (id, name), when it isn't the owner
SIGNED = {"listener", "understood", "heard", "tuned"}  # what everybody sees in the conversation, with a name

LEAD_S = 4.0            # players get this much notice of the next song, to load it
TICK_S = 0.2
DECIDE_S = 30.0         # with nothing ready, a saved song is chosen this long before it is needed
SKIP_FADE_S = 1.2       # when the listener skips
SEEK_FADE_S = 0.06
CUT_S = 0.35            # notice players get of a skip or a seek
BACK_S = 4.0            # "back" within this much of the start means the song before, later it means this one again
TALK_EVERY = (2, 3)     # songs between talk segments
TALK_IN_S = 1.2         # the band gets this long to step back before the RJ speaks
PUT_OFF = 2             # how often a talk waits for the live voice to be free again, rather than using another voice
TALK_OUT_S = 0.5        # and the next song starts this long after the last word
TALK_LINE_GAP_S = 0.12
LONGEST_TALK_S = 45
KEEP_SPEECH = 20
AWAY_S = 60             # with no page open for this long, pause: songs nobody hears only heat up the GPU
SOON_S = 80.0           # a change with less than this left of the song gets a short first song, to be in time
SHELF = 4               # discarded songs kept in case of an undo
KEEP_PLAYED = 6         # finished songs kept on disk, to go back to
UNFINISHED_S = 600      # a song file nobody knows is left alone for this long
RETRY_S = (2, 5, 15, 30)
LOG_LIMIT_BYTES = 5_000_000
USUAL_MAKE_S = 45.0     # a guess at how long a song takes, until some have been made
WORDS_S = 4.0           # and its lyrics
WARM_S = 40.0           # keep a line open to the RJ this long after the listener starts to talk
CHUNK_S = 0.12          # speech goes to players in pieces of about this size
CONVERSATION_S = 120.0  # after this long, either host may pick up
CHIME_IN = 0.5          # with two hosts on, how often the other one adds something
HARSH_GENRES = {"drum and bass", "heavy drum and bass"}  # busy drums: soften these fully
HOLD_AFTER_LIKE = 3     # songs to stay close after "more like this"
STARTS_REMEMBERED = 6   # opening songs of earlier evenings, not to be repeated
HOPELESS = -0.35        # a waiting song this far from the listener's taste is dropped after a dislike
EVERYTHING = StationState(genre=FOR_YOU, moods=(), instruments=())
RJ_MODES = ("on", "muted", "off")  # muted answers in writing, off only does what it is told
# Said by the backup voices when another song has to come first
MEANWHILE = ["It takes a minute to make, so one more song first.", "Give me one song to get it ready.", "One other song first, then it's yours."]


class Clock:
    """Real time, or faster for tests."""

    def __init__(self, rate: float = 1):
        self.rate, self._start, self._wall = rate, time.monotonic(), time.time()

    def now(self) -> float:
        return (time.monotonic() - self._start) * self.rate

    def wall(self, t: float) -> float:
        return self._wall + t / self.rate

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(max(0, seconds) / self.rate)


@dataclass
class Track:
    id: str
    title: str
    path: Path
    analysis: SongAnalysis
    state: StationState         # the station it was made for
    played_as: StationState     # what was actually asked for: tempo and key vary a little from song to song
    source: str = "new"         # or "saved"
    lyrics: str = ""
    made_in_s: float = 0
    other: "Track | None" = None  # a second version, to compare
    other_tried: bool = False
    band: Path | None = None    # the song without its singer
    requested: bool = False     # asked for by name: corrections don't remove it
    by: tuple[str, str] | None = None  # the guest who added it, as id and name
    kept: str | None = None     # its title in the listener's collection
    saved_as: str = ""          # its file in the library, for saved songs
    arrangement: Arrangement | None = None
    liked: bool | None = None   # the listener's thumb

    @property
    def features(self) -> list[str]:
        """What a like or a dislike of this song is about: see taste.py."""
        p, a = self.played_as, self.arrangement
        out = [*(f"genre:{g}" for g in [n for n, _ in p.blend] or [p.genre]), f"tempo:{tempo(p.bpm)}", f"mode:{p.key.split()[-1]}", *(f"mood:{m}" for m in p.moods), *(f"instrument:{i}" for i in p.instruments)]
        if a and a.words:
            out += [f"instrument:{i}" for i in sorted(names_in(a.words))]
        elif a:
            out += [*(f"part:{x}" for x in a.parts.values()), *([f"guest:{a.guest}"] if a.guest else []), f"colour:{a.colour}"]
        if p.has_vocals and (p.singer != "any" or a and a.voice):
            out.append(f"voice:{a.voice if a and a.voice else p.singer}")
        return list(dict.fromkeys(out))

    def public(self) -> dict:
        a = self.analysis
        return {"id": self.id, "title": self.title, "url": f"/audio/{self.id}", "source": self.source, "genre": self.played_as.genre, "blend": [n for n, _ in self.played_as.blend],
                "seconds": a.end, "gain": a.gain, "bpm": a.bpm, "bpm_confidence": a.bpm_confidence, "key": a.key,
                "key_confidence": a.key_confidence, "asked_bpm": self.played_as.bpm, "asked_key": self.played_as.key,
                "vocals": a.vocals, "parts": a.parts, "instruments": sorted(names_in(self.arrangement.described()) | set(self.played_as.instruments)) if self.arrangement else list(self.played_as.instruments), "lines": [x.model_dump() for x in a.lyrics], "lyrics": self.lyrics,
                "saved": self.kept is not None, "kept": self.kept, "requested": self.requested, "by": self.by[1] if self.by else "", "liked": self.liked, "band": self.arrangement.described() if self.arrangement else "",
                "other": {"id": self.other.id, "url": f"/audio/{self.other.id}"} if self.other else None}


@dataclass
class Answer:
    """One thing the listener said, and what came of it."""
    id: str
    text: str = ""
    lines: list[Line] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    arrives: dict | None = None
    ack_s: float | None = None
    hushed: bool = False      # the listener started talking again
    passed_on: bool = False   # they meant the other host
    spoke: bool = False
    acted: bool = False       # it did something, even if nothing changed

    def public(self) -> dict:
        return {"id": self.id, "text": self.text, "changes": self.changes, "notes": self.notes, "arrives": self.arrives}


@dataclass
class Playing:
    track: Track
    began: float      # station time when the song was at in_at
    in_at: float
    join: "Join | None" = None  # what led into it
    cue: int = 0                  # changes when the listener jumps: players must jump too
    fade_s: float = 0.3

    def position(self, t: float) -> float:
        return self.in_at + max(0.0, t - self.began)

    def when(self, position: float) -> float:
        return self.began + position - self.in_at


@dataclass
class Join:
    """The music under a talk segment, and what is said over it."""
    id: str
    path: Path
    seconds: float
    voices: list[dict] = field(default_factory=list)

    def public(self) -> dict:
        return {"id": self.id, "url": f"/audio/{self.id}", "seconds": self.seconds}


@dataclass
class Prepared:
    """The next change, worked out and rendered ahead of time."""
    key: tuple
    track: Track
    change: Transition
    task: asyncio.Task  # makes the Join, or None for a plain crossfade
    talk: Literal["break", "arrival"] | None = None


@dataclass
class Correction:
    at: float
    text: str
    sound: tuple
    ack_s: float
    audible_s: float | None = None


@dataclass
class Metrics:
    songs_made: int = 0
    songs_played: int = 0
    saved_played: int = 0
    failures: int = 0
    rejected: int = 0
    discarded: int = 0
    dead_air_s: float = 0
    cost_usd: float = 0
    buffer_seconds: dict[int, float] = field(default_factory=dict)  # how long the buffer spent at each level
    making_s: list[float] = field(default_factory=list)


def sound_of(state: StationState) -> tuple:
    """Two stations with the same sound can share songs. Topics are not part of it."""
    return (state.genre, state.bpm, state.key, state.moods, state.instruments, state.exclusions, state.station_type, state.clean_mode, state.sound, state.lead, state.singer, state.blend, state.balance, state.language if state.has_vocals else "")


def _manner(state: StationState) -> tuple[bool, bool]:
    """Funny or not, rapped or sung: what lyrics have to fit, apart from what they are about."""
    return state.station_type is StationType.unhinged, state.singer == "rap" or state.singer == "any" and "rap" in state.genre


def content_of(state: StationState) -> tuple:
    return (*sound_of(state), state.topics, state.lyric_style)


OUT_OF_WORDS = "the singer ran out of words"


def problem_with(track: Track, asked_s: float) -> str | None:
    """Songs not worth airing."""
    a = track.analysis
    if a.end - a.start < min(30, asked_s * 0.5):
        return "mostly silent"
    if track.played_as.has_vocals and a.vocal_confidence > 0 and sum(y - x for x, y in a.vocals) < 5:
        return "nobody is singing"
    if track.played_as.has_vocals and a.looping > 0.9:
        return "stuck in a loop"
    if track.played_as.has_vocals and lost_words(a.lyrics):
        return OUT_OF_WORDS
    return None


class Station:
    def __init__(self, providers: config.Providers, folder: Path = config.DATA, state: StationState | None = None,
                 clock: Clock | None = None, seed: int | None = None, second_versions: bool | None = None,
                 rjs: list[hosts.Host] | None = None):
        self.providers, self.clock, self.state = providers, clock or Clock(), state or StationState()
        self.folder, self.songs_folder = folder, folder / "songs"
        self.library, self.backup_language = Library(kept_folder=folder / "saved"), MockLanguage()
        settings = self._remembered()
        self.speech_folder, self.crossfade_s = folder / "speech", float(settings.get("crossfade_s", FADE_S))
        self.rjs = rjs or [hosts.with_voice(h, **settings.get("voice_choice", {}).get(h.name.lower(), {})) for h in hosts.chosen_hosts()]
        self.rj = settings.get("rj") if settings.get("rj") in RJ_MODES else "on"
        self.stations, self.taste = Stations(folder / "stations.json"), Taste(folder / "taste.json")
        self.own, self.book = Own(folder / "own.json"), Songbook(folder / "songbook.json")
        self.rng = random.Random(seed)
        self.second_versions = bool(settings.get("two_takes", False)) if second_versions is None else second_versions  # for calibration: make songs twice and ask which is better
        self.now: Playing | None = None
        self.coming: dict | None = None  # the agreed next song, once players have been told
        self.queue: list[Track] = []
        self.shelf: deque[Track] = deque()
        self.played: deque[Track] = deque(maxlen=KEEP_PLAYED)
        self.history: list[StationState] = []
        self.corrections: list[Correction] = []
        self.metrics = Metrics()
        self.making: str | None = None
        self.music_ready = True
        self.leave_now = False       # the listener wants a different sound as soon as possible
        self._hold: float = 0        # songs left without variation
        self._same: tuple[StationState, Arrangement] | None = None  # what those songs stay close to
        self._recent_genres: deque[str] = deque(maxlen=10)
        self._changed_at = -math.inf
        self._unused: tuple | None = None    # words for a song that couldn't be made, as the music model wasn't there yet
        self._writing: asyncio.Task | None = None  # spare lyrics
        self._recent_saved: deque[str] = deque(maxlen=8)
        self._wake = asyncio.Event()
        self._talking = asyncio.Lock()
        self._listeners: set[asyncio.Queue] = set()
        self._tasks: list[asyncio.Task] = []
        self._until_talk, self._put_off = self.rng.choice(TALK_EVERY), 0
        self._cue = 0
        self._paused_at: float | None = None
        self._paused_total = 0.0
        self._away = False                   # paused because nobody was listening
        self._alone_since: float | None = None
        self._prepared: Prepared | None = None
        self._speech: dict[str, Path] = {}   # newest last
        self._speaking: asyncio.Task | None = None
        self._answer: Answer | None = None   # being given right now
        self._warm: dict[str, asyncio.Task] = {}  # lines to the RJs, opened as the listener starts to talk
        self._last_word = ("", 0.0)          # who the listener was talking to, and when
        self._awaited: str | None = None     # what the listener asked for and hasn't heard yet
        self._intro: asyncio.Task | None = None  # a few words for when it comes
        self._making_since = 0.0
        self._talk: deque[str] = deque(maxlen=16)  # the conversation, for the RJ's memory
        self.hello: list[dict] = []          # played when somebody switches the radio on
        self.voice_s: list[float] = []       # from a message arriving to the RJ's first word being ready

    # ---- starting and stopping ----

    async def start(self) -> None:
        self.songs_folder.mkdir(parents=True, exist_ok=True)
        for old in [*self.songs_folder.glob("*.flac"), *self.speech_folder.glob("*.wav")]:  # left from the last run, nothing points to them any more
            old.unlink(missing_ok=True)
        if self.book.new:
            self.book.add(*self._before_the_songbook())
        t = self.air()
        first = self._opening()
        self._recent_saved.append(first.saved_as)
        self.now = Playing(first, t, first.analysis.start)
        self._count_play(first)
        self._tasks = [asyncio.create_task(self._say_hello()), asyncio.create_task(self._forever(self._play)), asyncio.create_task(self._forever(self._produce))]

    async def stop(self) -> None:
        tasks = [*self._tasks, self._speaking, self._intro, self._writing, *self._warm.values(), *([self._prepared.task] if self._prepared else [])]
        tasks = [t for t in tasks if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _forever(self, loop) -> None:
        """A bug in one loop must not take the station off air."""
        while True:
            try:
                await loop()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.metrics.failures += 1
                self._publish("problem", text=f"{loop.__name__}: {type(e).__name__}: {e}")
                await self.clock.sleep(1)

    # ---- listening to the listener ----

    async def say(self, text: str) -> dict:
        """Handle a typed message: answer it, and change the station if that was asked for."""
        return await self.converse(text) or await self._answer_in_steps(text)

    async def _answer_in_steps(self, text: str) -> dict:
        """Without the live voice: read the message, then write an answer, then speak it."""
        heard_at, wall = self.clock.now(), time.perf_counter()
        self.hush()
        if self.rj == "on":
            self._mm_hm()
        async with self._talking:
            context = self.context()
            try:
                meaning = await self.providers.language.interpret(text, self.state, context)
            except ProviderError as e:
                self._failed("language", e)
                meaning = await self.backup_language.interpret(text, self.state, context)
            playing = self.now.track
            changes, notes, override = self._act_on(meaning, text)
            if self.rj == "off":
                lines = []
                if override and override not in notes and not changes:
                    notes.append(override)
                elif not changes and not notes and not meaning.action:
                    notes.append("Nothing to change there.")
            elif meaning.replies and not override:
                lines = meaning.replies
            elif override:
                lines = [Line(host=self.rjs[0].name, text=override)]
            else:
                lines = await self.backup_language.talk("change" if changes else "unclear", self.state, changes or notes, self.rng.randrange(10**6), context)
            ack_s = round(time.perf_counter() - wall, 3)
            if changes and self._sound_now() != sound_of(self.state):
                self.corrections.append(Correction(heard_at, text, sound_of(self.state), ack_s))
            self._talk.append(f"Listener: {text}")
            if lines and not changes and not meaning.action and promised(" ".join(x.text for x in lines)):  # it said it would, and did nothing
                lines = [Line(host=self.rjs[0].name, text="I didn't catch what to change there. Name a genre, a mood, or a song to go by.")]
            if changes:
                arrives = self._arrival()
                if lines and arrives["another_first"] and self.now.track is playing:
                    lines = [*lines[:-1], lines[-1].model_copy(update={"text": lines[-1].text + " " + self.rng.choice(MEANWHILE)})]
            reply = {"id": uuid.uuid4().hex, "text": text, "changes": changes, "notes": notes, "arrives": arrives if changes else None, "lines": self._said(lines),
                     "ack_s": ack_s, "understood_by": meaning.source, "revision": self.state.revision}
            self._publish("heard", **reply)
            if self.rj == "on":
                self._speaking = asyncio.create_task(self._speak(lines, wall))
            return reply

    # ---- the live voice ----

    def listen(self) -> None:
        """The listener has started to talk: stop talking, and get ready to answer."""
        self.hush()
        live = self.providers.live
        if self.rj == "on" and live and live.ready and not self._warm:
            first, others = self._who_answers("")
            # With two of them on, both get ready: whoever is asked by name can take over at once
            self._warm = {h.name: asyncio.create_task(live.answering(h, [o for o in self.rjs if o != h], self.state, self.context())) for h in (first, *others)}
            asyncio.get_running_loop().call_later(WARM_S, self._cool, self._warm)

    def _cool(self, lines: dict[str, asyncio.Task]) -> None:
        """These lines won't be used after all."""
        if self._warm is lines:
            self._warm = {}
            for task in lines.values():
                asyncio.create_task(_hang_up(task))

    def _who_answers(self, text: str) -> tuple[hosts.Host, list[hosts.Host]]:
        """Whoever was spoken to by name, or is already in the conversation, or either of them."""
        talking = next((h for h in self.rjs if h.name == self._last_word[0] and self.clock.now() - self._last_word[1] < CONVERSATION_S), None)
        host = self._named(text) or talking or self.rng.choice(self.rjs)
        return host, [h for h in self.rjs if h != host]

    def _named(self, text: str) -> hosts.Host | None:
        named = [h for h in self.rjs if re.search(rf"\b{h.name}\b", text, re.I)]
        return named[0] if len(named) == 1 else None

    async def _line_for(self, text: str) -> Talk:
        """An open line to whoever should answer: the one opened when the listener began to talk, if it will do."""
        host = self._named(text) or next((h for h in self.rjs if h.name in self._warm), None) or self._who_answers(text)[0]
        return await self._line_to(host)

    async def _line_to(self, host: hosts.Host) -> Talk:
        if warm := self._warm.pop(host.name, None):
            try:
                talk = await warm
                if talk.host == host:
                    return talk
                await talk.close()
            except ProviderError:
                pass  # try once more
        return await self.providers.live.answering(host, [h for h in self.rjs if h != host], self.state, self.context())

    async def converse(self, said: str | bytes) -> dict | None:
        """Answer in the live voice, hearing the listener's own if it was spoken.
        None if that can't be done, before anything has been said or changed."""
        live = self.providers.live
        if self.rj != "on" or not live or not live.ready:
            return None
        heard_at, since = self.clock.now(), time.perf_counter()
        self.hush()
        async with self._talking:
            a = self._answer = Answer(uuid.uuid4().hex, said if isinstance(said, str) else "")
            if a.text:
                self._publish("listener", id=a.id, text=a.text)
            try:
                talk = await self._line_for(a.text)
                host = talk.host
                await self._live_turn(talk, said, a, since, heard_at)
                if a.passed_on:
                    a.passed_on = False
                    host = next(h for h in self.rjs if h != host)
                    talk = await self._line_to(host)
                    if isinstance(said, bytes):
                        a.text = ""  # it will be heard again
                    await self._live_turn(talk, said, a, since, heard_at)
                await self._keep_promise(a, heard_at)
                self._cool(self._warm)
                self._last_word = host.name, self.clock.now()
                await self._chime_in(a, host)
            except ProviderError as e:
                self._failed("live voice", e)
                if not a.lines and not a.changes and not a.spoke:
                    return None
                if not a.lines:  # the change is made but nobody has said so
                    a.lines = await self.backup_language.talk("change" if a.changes else "unclear", self.state, a.changes, self.rng.randrange(10**6), self.context())
                    self._speaking = asyncio.create_task(self._speak(a.lines))
            self._talk.append(f"Listener: {a.text or '(could not make it out)'}")
            reply = {**a.public(), "lines": self._said(a.lines), "ack_s": a.ack_s, "understood_by": live.name, "revision": self.state.revision}
            self._publish("heard", **reply)
            return reply

    async def _live_turn(self, talk: Talk, said: str | bytes, a: Answer, since: float | None = None, heard_at: float | None = None) -> None:
        """One host says something, passed on to players as it is spoken."""
        host, words, sound, heard = talk.host.name, "", b"", isinstance(said, str)
        voice = f"{a.id}_{len(a.lines)}_{host}"

        def do(name: str, wishes: dict) -> str | None:
            if name == "hand_over":
                a.passed_on = True
                return None
            a.ack_s = a.ack_s or round(time.perf_counter() - since, 3)
            result = self._carry_out(wishes, a)
            if a.changes and self._sound_now() != sound_of(self.state):
                self.corrections.append(Correction(heard_at, a.text, sound_of(self.state), a.ack_s))
            self._publish("understood", **a.public())
            return result

        try:
            await talk.send(said)
            async for kind, what in talk.events(do):
                if a.passed_on or a.hushed and kind == "sound":
                    break  # anything asked for has been done by now
                if kind == "listener":
                    a.text = a.text if heard else a.text + what
                    continue
                if not heard:  # the listener's words are complete once the answer starts
                    heard, a.text = True, a.text.strip()
                    self._publish("listener", id=a.id, text=a.text)
                if kind == "words":
                    words += what
                    if problem(words, self.state.clean_mode, lyrics=True):
                        self.hush()
                        words = ""
                        break
                    self._publish("caption", id=voice, host=host, text=tidy(words))
                else:
                    if since is not None and not a.spoke:
                        self.voice_s = [*self.voice_s[-99:], round(time.perf_counter() - since, 2)]
                    a.spoke = True
                    sound += what
                    if len(sound) >= CHUNK_S * 2 * VOICE_RATE:
                        self._publish("speech", id=voice, host=host, sound=base64.b64encode(sound).decode())
                        sound = b""
        finally:
            if sound and not a.hushed:
                self._publish("speech", id=voice, host=host, sound=base64.b64encode(sound).decode())
            self._publish("speech_end", id=voice)
            if tidy(words):
                a.lines.append(Line(host=host, text=tidy(words)))
            asyncio.create_task(talk.close())

    async def _keep_promise(self, a: Answer, heard_at: float) -> None:
        """Now and then the live voice says it will change something and forgets to. Work out what it meant, and do it."""
        said = " ".join(x.text for x in a.lines)
        if a.acted or a.changes or not a.text:
            return
        language = languages.asked_for(a.text, self.state.language)
        if language is not None and language != self.state.language:
            return self._put_right(a, Interpretation(patch=StatePatch(language=language)), heard_at)
        if not promised(said):
            return
        try:
            meaning = await self.providers.language.interpret(f"{a.text}\n(You have already answered them: {json.dumps(said)}. Fill in the changes that answer promised.)", self.state, self.context())
        except ProviderError as e:
            return self._failed("language", e)
        meaning.action, meaning.replies = None, []  # only the sound: nothing sudden after the fact
        self._put_right(a, meaning, heard_at)

    def _put_right(self, a: Answer, meaning: Interpretation, heard_at: float) -> None:
        a.changes, a.notes, _ = self._act_on(meaning, a.text)
        if a.changes:
            a.arrives = self._arrival()
            if self._sound_now() != sound_of(self.state):
                self.corrections.append(Correction(heard_at, a.text, sound_of(self.state), a.ack_s or 0))
            self._publish("understood", **a.public())

    async def _chime_in(self, a: Answer, host: hosts.Host) -> None:
        """With two of them on, the other one may have something to add. And a host who was just brought on says hello."""
        arrived = [h for h in self.rjs if h.name != host.name]
        if a.hushed or not a.lines or not arrived:
            return
        newcomer = host not in self.rjs
        if not newcomer and self.rng.random() > CHIME_IN:
            return
        other = arrived[0]
        cue = f'The listener said: "{a.text}". {host.name} answered: "{a.lines[-1].text}". '
        cue += "You are taking over right now. Say so in one short line." if newcomer else "Add a dig, a comeback or a second opinion, under twelve words. Don't repeat any of it."
        talk = await self.providers.live.aside(other, [h for h in self.rjs if h != other], self.state, self.context())
        await self._live_turn(talk, cue, a)

    def _carry_out(self, wishes: dict, a: Answer) -> str:
        """Do what the live voice understood. Returns what it should tell the listener."""
        meaning = read_meaning(wishes)
        meaning.source, a.acted = "gemini live", True
        before, revision = self.rjs, self.state.revision
        changes, notes, spoken = self._act_on(meaning, a.text)
        a.changes, a.notes = [*a.changes, *changes], [*a.notes, *notes]
        out = []
        if spoken:
            out.append(f'Done, or not, as this says: "{spoken}"')
        if self.rjs != before:
            out.append("You are handing over to the other host. Say a very short goodbye." if len(self.rjs) == 1 else "You are both on now.")
        out += [f"Not done: {n}" for n in notes]
        if self.state.revision != revision:
            a.arrives = self._arrival()
            out.append(f"Changed: {'; '.join(changes) or meaning.action.replace('_', ' ')}. {self._when(a.arrives)}")
        elif not meaning.action:
            out.append("Nothing changed: the station is already like that, or it can't be done. Don't say you changed anything. If they still can't hear what they asked for, "
                       "call radio again with a new, much stronger `sound` that puts it first.")
        return " ".join(out) or "Done."

    def _arrival(self) -> dict:
        """When a change just made will be heard, and whether another song has to come first."""
        now, t = self.now, self.air()
        left = now.when(now.track.analysis.end) - t
        if self._answers():
            wait = 0.0
        else:
            recent = sorted(self.metrics.making_s[-5:])
            usual = recent[len(recent) // 2] if recent else USUAL_MAKE_S
            busy = max(3.0, usual - (time.perf_counter() - self._making_since)) if self.making else 0
            wait = config.COMBINE_S + busy + WORDS_S + usual + LEAD_S
        another = bool(self.coming) or wait > left or bool(now.join and now.began > t)
        if not another:
            wait = left  # nobody's song is cut short. The page says when the new one is ready, and can play it at once
        return {"in_s": round(wait), "another_first": another, "after_this": not another}

    def _answers(self) -> Track | None:
        """The waiting song that has what the listener asked for."""
        return next((x for x in self.queue if not x.requested and x.source == "new" and content_of(x.state) == content_of(self.state)), None)

    def _when(self, arrives: dict) -> str:
        if not self.music_ready:
            return "The band is still setting up, so it will take a couple of minutes. Another song plays till then: tell them so."
        if arrives["another_first"]:
            return ("But it has to be made first, and this song ends before it's ready. So the next song is something else, and theirs comes in after that one. "
                    "Say both things in your own words: you're looking for it, and here's another one till then. Don't say it comes after this song.")
        return "The next song will have it. This one plays to its end first, unless they press Play now when the page says theirs is ready."

    def tune(self, patch: StatePatch) -> dict:
        """Changes made with the page's own controls. The RJ doesn't comment on those."""
        changes, notes, _ = self._act_on(Interpretation(patch=patch, source="controls"), "")
        arrives = self._arrival() if changes else None
        if changes:
            self._publish("tuned", changes=changes, notes=notes, arrives=arrives)
        return {"changes": changes, "notes": notes, "arrives": arrives}

    def _act_on(self, meaning: Interpretation, text: str = "") -> tuple[list[str], list[str], str | None]:
        """Do what was asked. Returns the changes, any notes, and what the RJ must say (if not up to them)."""
        spoken, notes, changes = None, list(meaning.notes), []
        before = self.state
        alike = self._sound_like(meaning, text, notes)
        if meaning.action:
            spoken, certain = self._do(meaning.action, meaning.target)
            if meaning.replies and certain:  # the AI already has something better to say
                spoken = None
        if meaning.patch.language is None and not meaning.action:  # the AI says "English, got it" and now and then leaves the form empty
            meaning.patch.language = languages.asked_for(text, before.language)
        new, changes = apply_patch(self.state, self._safe(meaning, notes))
        if meaning.action == "station" and new != before:
            self._switch_to(new, remember=False)  # tuning in was one step already
            changes = describe(before, new)
            self._asked(text or f"the station {new.name}")
        elif alike:
            self._switch_to(new, remember=not self.history or self.history[-1] is not before)
            self._hold = HOLD_AFTER_LIKE
            changes = [f"sounds like: {alike}", *describe(before, new)]
            self._asked(text or f"songs like {alike}")
        elif changes:
            if spoken and meaning.action == "play":  # they don't have that song, and are making something instead
                spoken = None if meaning.replies else "I don't have that one, so I'm making you something."
            if meaning.action != "more_like_this":
                self._hold = 0
            leaving = self.leave_now
            self._switch_to(new)
            if meaning.action == "more_like_this":  # that is no wish for another sound
                self.leave_now = leaving
            self._asked(text or "; ".join(changes))
        return changes, notes, spoken

    def _sound_like(self, meaning: Interpretation, text: str, notes: list[str]) -> str | None:
        """Make the next songs like one the listener named. Returns its title."""
        titles = self.song_titles()
        wanted = meaning.like_song or (meaning.target if meaning.action == "more_like_this" else None)
        title = song_to_match(text, titles) or wanted and match_title(wanted, titles)
        if title is None:
            if meaning.like_song:
                notes.append(f"I don't know a song called {meaning.like_song[:60]} to go by.")
            return None
        if meaning.action is None and song_to_play(text, titles) == title:
            meaning.action, meaning.target = "play", title
        elif meaning.action in ("more_like_this", "keep_vibe"):  # that would be about the song that's on
            meaning.action = None
        elif meaning.action == "play" and only_compared(text, title):
            meaning.action = None
        track = next((t for t in self.tracks().values() if title in (t.title, t.kept)), None)
        track = track or self._as_track(next(s for s in self.library.everything if s.title == title))
        old = self.state
        if meaning.source == "rules":  # "why are you playing me jazz, play songs like that one" isn't a wish for jazz
            meaning.patch.genre = None
        if meaning.source == "rules" and not re.search(r"(?i)energetic|more energy", text):  # "the same energy" isn't a wish for more of it
            meaning.patch.add_moods = [m for m in meaning.patch.add_moods if m != "energetic"]
        self._switch_to(track.played_as.model_copy(update={"revision": old.revision + 1, "topics": old.topics, "lyric_style": old.lyric_style, "language": old.language, "clean_mode": old.clean_mode, "name": "",
                                                           "exclusions": tuple(dict.fromkeys([*old.exclusions, *track.played_as.exclusions]))}))
        self._same = (track.played_as, track.arrangement) if track.arrangement else None
        return title

    def _asked(self, what: str) -> None:
        """Remember what the listener is waiting for, to say so when it comes."""
        self._awaited = what
        if self._intro:
            self._intro.cancel()
            self._intro = None

    # ---- the listener's own stations ----

    def _checked(self, want: StationState) -> tuple[StationState, list[str]]:
        """A station somebody designed, with anything that can't go on air left out."""
        notes, clean = [], want.clean_mode

        def fine(text: str) -> bool:
            if why := problem(text, clean):
                notes.append(why)
            return not why

        def tidied(items, most: int, long: int = 40) -> tuple[str, ...]:
            return tuple([x for x in dict.fromkeys(" ".join(i.split())[:long] for i in items) if x and fine(x)][:most])

        banned = tuple(x for x in tidied(want.exclusions, 12) if x not in ALWAYS_AROUND)
        instruments = tuple(x for x in tidied((without_artists(i) for i in want.instruments), MAX_INSTRUMENTS) if x not in banned)
        sound, name, genre = without_artists(" ".join(want.sound.split()))[:160], " ".join(want.name.split())[:40], without_artists(" ".join(want.genre.lower().split()))[:40]
        return StationState(revision=self.state.revision + 1, genre=genre if genre and fine(genre) else self.state.genre, bpm=want.bpm, key=want.key,
                            moods=tidied(want.moods, MAX_MOODS), instruments=instruments, exclusions=banned, station_type=want.station_type,
                            topics=tidied(want.topics, MAX_TOPICS, 80), clean_mode=clean, sound=sound if fine(sound) else "",
                            lyric_style=tidied(want.lyric_style, MAX_LYRIC_STYLE, 80), language=languages.named(want.language), lead=want.lead if want.lead in instruments else "", singer=want.singer,
                            blend=want.blend if want.blend == blend.genres(dict(want.blend)) and len(want.blend) > 1 and want.blend[0][0] == genre else (),
                            balance=want.balance if want.balance == blend.instruments(dict(want.balance)) and {i for i, _ in want.balance} <= set(instruments) else (),
                            name=name if fine(name) else ""), notes

    def design(self, want: StationState, save: bool = False) -> dict:
        """Tune to a station somebody put together themselves, and keep it if asked."""
        new, notes = self._checked(want)
        if save and new.name:
            self.stations.save(new)
            self._publish("stations")
        return self._tune_in(new, notes)

    def tune_to(self, name: str) -> dict | None:
        """One of the listener's saved stations."""
        found = self.stations.get(name)
        return found and self._tune_in(found.model_copy(update={"revision": self.state.revision + 1}), [])

    def _tune_in(self, new: StationState, notes: list[str]) -> dict:
        changes = describe(self.state, new)
        arrives = None
        if new.model_copy(update={"revision": self.state.revision}) != self.state:
            self._hold = 0
            self._switch_to(new)
        if changes:
            self._asked(f"the station {new.name}" if new.name else "; ".join(changes))
            arrives = self._arrival()
            self._publish("tuned", changes=changes, notes=notes, arrives=arrives)
        return {"changes": changes, "notes": notes, "arrives": arrives}

    def delete_station(self, name: str) -> bool:
        done = self.stations.delete(name)
        if done:
            if self.state.name and not self.stations.get(self.state.name):
                self.state = self.state.model_copy(update={"name": ""})  # the music stays as it is
            self._publish("stations")
        return done

    def set_rj(self, mode: str) -> None:
        """On, muted (answers in writing) or off (does what it is told without a word)."""
        if mode == self.rj:
            return
        self.rj = mode
        self._remember(rj=mode)
        if mode != "on":
            self._stop_talking()
        self._publish("rj", mode=mode)

    def _stop_talking(self) -> None:
        self.hush()
        self._cool(self._warm)
        self.hello = []
        if self._intro:
            self._intro.cancel()
            self._intro = None
        t, join = self.air(), self.coming["join"] if self.coming else None
        if self._prepared and self._prepared.talk:
            self._prepared.task.cancel()
            self._prepared = None
        if join and self.coming["at"] - t > CUT_S + 0.4:  # a talk segment was agreed: join the songs in the ordinary way instead
            self._forget_plans()
            self._cut_to(self.now.track, self.now.position(self.air() + (0 if self.paused else CUT_S)))
        elif self.now and self.now.join and self.now.began - t > CUT_S:  # in the middle of one: straight to the song
            self._cut_to(self.now.track, self.now.in_at)

    def _safe(self, meaning: Interpretation, notes: list[str]):
        """Whoever read the message, the same checks apply to what goes into the songs."""
        patch = meaning.patch
        for name in ("add_topics", "add_lyric_style"):
            good = []
            for wish in getattr(patch, name):
                if why := problem(wish, self.state.clean_mode or bool(patch.clean_mode)):
                    notes.append(why)
                else:
                    good.append(wish)
            patch = patch.model_copy(update={name: good})
        return patch

    def _do(self, action: str, target: str | None) -> tuple[str, bool]:
        """Carry out an action. Returns what to say about it, and whether it went as asked."""
        if action == "undo":
            if not self.history:
                return "There's nothing to undo.", False
            old, back = self.state, self.history.pop()
            self._switch_to(back.model_copy(update={"revision": old.revision + 1}), remember=False)
            return "Fine, back to how it was.", True
        if action == "skip":
            self.next()
            return "Next one, then.", True
        if action == "previous":
            self.previous()
            return f"Once more, then. {self.now.track.title}.", True
        if action == "keep_vibe":
            self._stay_close()
            self._hold = math.inf
            return "Noted. Nobody touches anything.", True
        if action == "more_like_this":
            liked = self.now.track.played_as
            self._switch_to(liked.model_copy(update={"revision": self.state.revision + 1, "topics": self.state.topics,
                                                     "clean_mode": self.state.clean_mode, "lyric_style": self.state.lyric_style, "language": self.state.language}))
            self._hold = HOLD_AFTER_LIKE
            self._stay_close()
            self.leave_now = False
            if self.now.track.liked is None:
                self.like(self.now.track.id, True)
            return f"More like {self.now.track.title}, then.", True
        if action == "dislike":
            gone = self.now.track.title
            self.like(self.now.track.id, False)
            return f"{gone} is off. I'll steer away from that sort of thing.", True
        if action == "pause":
            already = self.paused
            self.pause()
            return ("We're already stopped. Say the word and I'll press play." if already else
                    "Alright, holding it there. I'll keep the band working while you're gone."), True
        if action == "resume":
            was = self.paused
            self.resume()
            return ("And we're back." if was else "It's already playing. That's the noise you can hear."), True
        if action == "save":
            title = self.save(self.now.track.id)
            return f"Saved. Ask for {title} whenever you like.", True
        if action == "play":
            return self.request(target or "")
        if action == "remove":
            track = next((t for t in self.queue if t.title == match_title(target or "", [q.title for q in self.queue])), None)
            if track is None:
                return "I can't find that one in the line-up.", False
            self.remove(track.id)
            return f"{track.title} is out. Never liked the bridge anyway.", True
        if action == "station":
            found = self.stations.get(target or "")
            if found is None:
                return "There's no station of yours by that name.", False
            self._hold = 0
            self._switch_to(found.model_copy(update={"revision": self.state.revision + 1}))
            return f"Tuning to {found.name}.", True
        if action == "rj":
            wanted = {"mute": "muted", "unmute": "on"}.get((target or "").lower(), (target or "").lower())
            if wanted not in RJ_MODES:
                return "On, muted or off?", False
            self.set_rj(wanted)
            return {"on": "And I'm back.", "muted": "I'll write, then.", "off": "The RJ is off."}[wanted], False
        if action == "host":
            if self.rj != "on":
                self.set_rj("on")
            wanted = (target or "").lower()
            if wanted == "both":
                self.set_hosts(list(hosts.HOSTS))
                return "Both of us, then. Nobody will get a word in.", True
            if wanted not in hosts.HOSTS:
                return "Nobody by that name works here.", False
            self.set_hosts([wanted])
            return f"{self.rjs[0].name} here. What are we playing?", False  # said by the new host, not the old one
        return "", True

    # ---- what the page's buttons do, also used by the RJ ----

    @property
    def paused(self) -> bool:
        return self._paused_at is not None

    def pause(self) -> None:
        if not self.paused:
            self._paused_at = self.clock.now()
            self._publish("paused")
            self._wake.set()  # a pause is a good time to get ahead

    def resume(self) -> None:
        if self.paused:
            self._paused_total += self.clock.now() - self._paused_at
            self._paused_at, self._away, self._alone_since = None, False, None
            self._last_tick = self.air()
            self._publish("resumed")

    def air(self) -> float:
        """Station time: the clock, minus the time spent paused."""
        return (self._paused_at if self.paused else self.clock.now()) - self._paused_total

    def next(self) -> None:
        """Straight to the next song."""
        self.resume()
        if self.now.join and self.now.began - self.air() > CUT_S:  # it's already on its way in: skip the talking
            return self._cut_to(self.now.track, self.now.in_at)
        track = self.coming["track"] if self.coming else self.queue[0] if self.queue else self._saved_track()
        self._forget_plans()
        self.played.append(self.now.track)
        self._take(track)
        self._cut_to(track, track.analysis.start, self._skip_fade())
        self._count_play(track)
        self._heard_change(track, self.air())
        self._until_talk -= 1
        self._tidy()
        self._wake.set()

    def previous(self) -> None:
        """Back to the start of this song, or if it has only just begun, to the one before."""
        self.resume()
        now = self.now
        self._forget_plans()
        before = next((t for t in reversed(self.played) if t.path.exists()), None)
        if now.position(self.air()) - now.track.analysis.start > BACK_S or before is None:
            return self._cut_to(now.track, now.track.analysis.start)
        self.played.remove(before)
        now.track.other_tried = True  # no need to make another take of a song that has aired
        self.queue.insert(0, now.track)
        self._cut_to(before, before.analysis.start, self._skip_fade())
        self._tidy()

    def seek(self, track_id: str, position: float) -> bool:
        """Move around in the song that's playing."""
        a = self.now.track.analysis
        if self.now.track.id != track_id:
            return False
        self._forget_plans()
        self._cut_to(self.now.track, min(max(position, a.start), max(a.start, a.end - 1)))
        return True

    def _skip_fade(self) -> float:
        return min(SKIP_FADE_S, max(self.crossfade_s, 2 * SEEK_FADE_S))

    def _call_off(self) -> None:
        """The song agreed to come next is no longer wanted: carry on with this one instead."""
        c = self.coming
        if not c or c["track"].requested or content_of(c["track"].state) == content_of(self.state) or c["at"] - self.air() < CUT_S + 0.4:
            return
        self._forget_plans()
        self._cut_to(self.now.track, self.now.position(self.air() + (0 if self.paused else CUT_S)))

    def _cut_to(self, track: Track, in_at: float, fade_s: float = SEEK_FADE_S) -> None:
        self._cue += 1
        self.now = Playing(track, self.air() + (0 if self.paused else CUT_S), in_at, cue=self._cue, fade_s=fade_s)
        self._last_tick = self.air()
        self._publish("now", track=track.public(), change="the listener moved")

    def _forget_plans(self) -> None:
        """The next change is off. If its song had been promised, it is still next."""
        if self._prepared:
            self._prepared.task.cancel()
        c, self._prepared, self.coming = self.coming, None, None
        if c and (c["track"].source == "new" or c["track"].requested):
            self.queue.insert(0, c["track"])

    def set_crossfade(self, seconds: float) -> None:
        """0 turns it off: each song plays to its end and the next one starts."""
        self.crossfade_s = min(max(seconds, 0), LONGEST_FADE_S)
        if self._prepared and not self._prepared.talk:
            self._prepared.task.cancel()
            self._prepared = None
        self._remember(crossfade_s=self.crossfade_s)
        self._publish("settings")

    def _remembered(self) -> dict:
        try:
            return json.loads((self.folder / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _remember(self, **settings) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / "settings.json").write_text(json.dumps({**self._remembered(), **settings}), encoding="utf-8")
        except OSError:
            pass

    def _wall(self, air: float) -> float:
        """Real time for a moment in station time (if paused, as though it resumed now)."""
        waiting = self.clock.now() - self._paused_at if self.paused else 0
        return self.clock.wall(air + self._paused_total + waiting)

    def remove(self, track_id: str) -> bool:
        """Take a waiting song out of the line-up."""
        track = next((t for t in self.queue if t.id == track_id), None)
        if track is None:
            return False
        self.queue.remove(track)
        self._publish("buffer", level=len(self.queue), removed=track.title)
        self._tidy()
        self._wake.set()
        return True

    def _stay_close(self) -> None:
        track = self.now.track
        self._same = (track.played_as, track.arrangement) if track.arrangement else None

    def like(self, track_id: str, liked: bool | None) -> bool:
        """The thumbs. A dislike also moves on. None takes it back."""
        track = self.tracks().get(track_id)
        if track is None:
            return False
        self._judge(track, liked)
        if liked is False:
            for t in [t for t in self.queue if not t.requested and self.taste.of(t.features) < HOPELESS]:
                self.queue.remove(t)
                self.metrics.discarded += 1
        fixed = [t for t in self.queue if t.requested]  # what fits their taste best goes first
        self.queue = fixed + sorted((t for t in self.queue if not t.requested), key=lambda t: -self.taste.of(t.features))
        if liked is False and track is self.now.track:
            self.next()
        self._wake.set()
        return True

    def _judge(self, track: Track, liked: bool | None) -> None:
        track.liked = liked
        self.taste.rate(track.saved_as or track.id, track.title, liked, track.features)
        self._publish("liked", title=track.title, liked=liked)

    def forget_taste(self) -> None:
        self.taste.forget()
        for t in self.tracks().values():
            t.liked = None
        self._publish("taste")

    def save(self, track_id: str) -> str | None:
        """Keep a song for good. Returns its title in the collection."""
        track = self.tracks().get(track_id)
        if track is None:
            return None
        if track.kept is None:
            p = track.played_as
            saved = self.library.keep(track.path, track.band, track.analysis, title=track.title, genre=p.genre, bpm=p.bpm, key=p.key,
                                      instruments=list(p.instruments), moods=list(p.moods), vocals=p.has_vocals, lyrics=track.lyrics,
                                      comedy=p.station_type is StationType.unhinged, clean=not problem(track.lyrics, clean=True, lyrics=True),
                                      station=p.model_dump(mode="json"), arrangement=track.arrangement.model_dump() if track.arrangement else {})
            track.kept = saved.title
            self._publish("saved", title=saved.title)
            if track.liked is None:  # nobody keeps a song they don't like
                self._judge(track, True)
        return track.kept

    def unsave(self, title: str) -> bool:
        playing = [t for t in self.tracks().values() if t.kept == title]
        for t in playing:
            self._borrow(t)
            t.kept = None
        done = self.library.forget(title)
        if done:
            self._publish("unsaved", title=title)
        return done

    def _borrow(self, track: Track) -> None:
        """Its saved files are about to go. While it can still be played, or kept again after all, it needs its own."""
        self.songs_folder.mkdir(parents=True, exist_ok=True)
        for which in ("path", "band"):
            path = getattr(track, which)
            if path and path.parent == self.library.kept_folder:
                own = self.songs_folder / f"{track.id}{'' if which == 'path' else '_band'}{path.suffix}"
                try:
                    shutil.copy2(path, own)
                    setattr(track, which, own)
                except OSError:
                    pass  # it plays on from what the player has already

    def request(self, title: str) -> tuple[str, bool]:
        """Play a song somebody asked for by name, now."""
        found = match_title(title, self.song_titles())
        if found is None:
            return "I don't have that one. I can only play songs I've made or you've saved.", False
        if found == self.now.track.title and not self.coming:
            return f"{found} is on right now. Listen closer.", True
        if self.coming and found == self.coming["track"].title:
            self.next()
            return f"{found}. Here it is.", True
        track = next((t for t in [*self.queue, *self.shelf, *reversed(self.played)] if t.title == found and t.path.exists()), None)
        if track is None:
            saved = next(s for s in self.library.everything if s.title == found)
            track = self._as_track(saved)
        self._forget_plans()  # may put a song back in the line-up
        for pile in (self.queue, self.shelf, self.played):
            if track in pile:
                pile.remove(track)
        track.requested = True
        self.queue.insert(0, track)
        self.next()
        return f"{found}. Here it is.", True

    def alike(self, title: str) -> dict | None:
        """The page's own "more like this one", for any song."""
        if title not in self.song_titles():
            return None
        meaning = Interpretation(patch=StatePatch(), like_song=title, source="controls")
        changes, notes, _ = self._act_on(meaning)
        arrives = self._arrival()
        self._publish("tuned", changes=changes, notes=notes, arrives=arrives)
        return {"changes": changes, "notes": notes, "arrives": arrives}

    def reorder(self, ids: list[str]) -> None:
        """The waiting songs in the listener's own order. Any they left out, as they may have just arrived, go last."""
        place = {id_: n for n, id_ in enumerate(ids)}
        self.queue.sort(key=lambda t: place.get(t.id, len(place)))
        self._publish("buffer", level=len(self.queue))
        self._wake.set()

    def clear_queue(self) -> int:
        """Take out what people added. The station's own songs stay."""
        added = [t for t in self.queue if t.requested]
        self.queue = [t for t in self.queue if not t.requested]
        self._publish("buffer", level=len(self.queue))
        self._tidy()
        self._wake.set()
        return len(added)

    def queue_up(self, title: str, first: bool = False, by: tuple[str, str] | None = None) -> str | None:
        """Play a song after this one, or behind any others lined up the same way. Returns its title."""
        found = match_title(title, self.song_titles())
        if found is None or found == self.now.track.title or self.coming and self.coming["track"].title == found:
            return None
        track = next((t for t in [*self.queue, *self.shelf, *reversed(self.played)] if t.title == found and t.path.exists()), None)
        track = track or self._as_track(next(s for s in self.library.everything if s.title == found))
        for pile in (self.queue, self.shelf, self.played):
            for same in [t for t in pile if t.id == track.id]:
                pile.remove(same)
        track.requested, track.by = True, by
        at = 0 if first else max((i + 1 for i, t in enumerate(self.queue) if t.requested), default=0)
        self.queue.insert(at, track)
        self._publish("buffer", level=len(self.queue), lined_up=track.title)
        self._wake.set()
        return track.title

    def rename(self, title: str, new: str) -> str | None:
        """Another name for a saved song, everywhere it is shown."""
        done = self.library.rename(title, " ".join(new.split())[:80])
        if done:
            for t in [*self.tracks().values()]:
                if t.kept == title:
                    t.kept = t.title = done
            self._publish("renamed", title=done)
        return done

    def file_of(self, title: str) -> Path | None:
        """The sound of any song that can be asked for by name."""
        track = next((t for t in self.tracks().values() if t.title == title and t.path.exists()), None)
        return track.path if track else next((s.path for s in self.library.everything if s.title == title), None)

    def set_two_takes(self, on: bool) -> None:
        self.second_versions = on
        self._remember(two_takes=on)
        if not on:
            for t in self.queue:
                t.other = None
            self._tidy()
        self._publish("settings")
        self._wake.set()

    def song_titles(self) -> list[str]:
        """Every song that can be asked for by name."""
        now = ([self.now.track.title] if self.now else []) + ([self.coming["track"].title] if self.coming else [])
        ours = [*now, *(t.title for t in [*self.queue, *self.played, *self.shelf]), *(t.title for t in self.library.everything)]
        return list(dict.fromkeys(ours))

    def set_hosts(self, names: list[str], styles: dict[str, str] | None = None) -> None:
        styles = {**{h.name.lower(): h.style for h in self.rjs}, **(styles or {})}
        chosen = [n for n in hosts.HOSTS if n in names] or ["rakim"]
        self.rjs = [hosts.with_style(hosts.HOSTS[n], styles.get(n, hosts.HOSTS[n].style)) for n in chosen]
        mine = self._remembered().get("voice_choice", {})
        self.rjs = [hosts.with_voice(h, **mine.get(h.name.lower(), {})) for h in self.rjs]
        self._cool(self._warm)
        self._publish("hosts", names=[h.name for h in self.rjs])

    def set_voice(self, name: str, tone: str | None = None, accent: str | None = None) -> bool:
        """Give a host another tone of voice or accent. Whatever isn't given stays."""
        if tone not in (None, *hosts.TONES.get(name, ())) or accent not in (None, *hosts.ACCENTS):
            return False
        chosen = self._remembered().get("voice_choice", {})
        self._remember(voice_choice={**chosen, name: {**chosen.get(name, {}), **({"tone": tone} if tone else {}), **({"accent": accent} if accent else {})}})
        self.set_hosts([h.name.lower() for h in self.rjs])
        return True

    # ---- the RJ's voice ----

    def context(self) -> Context:
        return Context(hosts=[(h.name, h.style, h.about) for h in self.rjs], playing=self.now.track.title if self.now else "",
                       queue=[t.title for t in self.queue], songs=self.song_titles() if self.now else [], talk=list(self._talk), paused=self.paused, stations=[s.name for s in self.stations.all])

    def _said(self, lines: list[Line]) -> list[dict]:
        lines = [Line(host=x.host, text=plain(x.text)) for x in lines]
        self._talk.extend(f"{x.host}: {x.text}" for x in lines)
        return [x.model_dump() for x in lines]

    def _mm_hm(self) -> None:
        """A small sound straight away, like anyone makes while they think of an answer."""
        quick = getattr(self.providers.speech, "quick", None)
        host = self.rjs[0]
        if speech := quick and quick(host, self.rng):
            self._speech[speech.path.stem] = speech.path
            self._publish("voice", id=speech.path.stem, url=f"/audio/{speech.path.stem}", seconds=speech.seconds, host=host.name, text="", quick=True)

    def hush(self) -> None:
        """The listener is talking: stop."""
        if self._answer:
            self._answer.hushed = True
        if self._speaking and not self._speaking.done():
            self._speaking.cancel()
        self._publish("hush")

    def _intro_voices(self) -> list[dict]:
        task = self._intro
        return task.result() if task and task.done() and not task.cancelled() and not task.exception() else []

    async def _perform(self, event: DjEvent, details: list[str]) -> list[dict]:
        """Something for the RJs to say later on, as sound."""
        live = self.providers.live
        if live and live.ready:
            try:
                clips = await live.perform(event, self.rjs, self.state, details, self.rng, self.context())
                return [await asyncio.to_thread(self._keep_clip, c) for c in clips]
            except ProviderError as e:
                self._failed("live voice", e)
        ask = (event, self.state, details, self.rng.randrange(10**6), self.context())
        try:  # nobody would notice a hello or an intro written by hand, so save the free calls for the rest
            lines = await (self.providers.language if event == "break" else self.backup_language).talk(*ask)
        except ProviderError as e:
            self._failed("language", e)
            lines = await self.backup_language.talk(*ask)
        return [await self._voice(x, urgent=event != "break") for x in lines]

    def _keep_clip(self, clip: Clip) -> dict:
        path = self.speech_folder / f"{uuid.uuid4().hex}.wav"
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(path, clip.sound, VOICE_RATE)
        self._speech[path.stem] = path
        return {"id": path.stem, "url": f"/audio/{path.stem}", "seconds": round(len(clip.sound) / VOICE_RATE, 3), "host": clip.host, "text": clip.text}

    async def _voice(self, line: Line, urgent: bool = True) -> dict:
        """Turn a line into sound. The result is what players need to play it."""
        host = next((h for h in [*self.rjs, *hosts.HOSTS.values()] if h.name == line.host), self.rjs[0])
        speech = await self.providers.speech.speak(line.text, self.speech_folder, host, urgent)
        self._speech[speech.path.stem] = speech.path
        keep = {x["id"] for x in [*self.hello, *(v for j in self.joins() for v in j.voices), *self._intro_voices()]}
        for old in [i for i in self._speech if i not in keep][:-KEEP_SPEECH]:
            path = self._speech.pop(old)
            try:
                if path.parent == self.speech_folder:  # the ready-made sounds stay
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        return {"id": speech.path.stem, "url": f"/audio/{speech.path.stem}", "seconds": speech.seconds, "host": line.host, "text": speech.text}

    async def _speak(self, lines: list[Line], since: float | None = None) -> None:
        """Say something now, over the dipped music. Sentence by sentence, so it starts sooner."""
        try:
            for line in lines:
                for sentence in sentences(line.text):
                    voice = await self._voice(Line(host=line.host, text=sentence))
                    if since is not None:
                        self.voice_s = [*self.voice_s[-99:], round(time.perf_counter() - since, 2)]
                        since = None
                    self._publish("voice", **voice)
        except ProviderError as e:
            self._failed("speech", e)

    async def _say_hello(self) -> None:
        if self.rj != "on":
            return
        try:
            hello = await self._perform("welcome", [])
            if self.rj != "on":  # switched off in the meantime
                return
            self.hello = hello
            self._said([Line(host=v["host"], text=v["text"]) for v in self.hello])
            self._publish("hello")
        except ProviderError as e:
            self._failed("speech", e)

    async def _make_join(self, old: Track, new: Track, change: Transition, talk: str | None) -> Join | None:
        """What goes between two songs, or None for a plain crossfade."""
        if not talk:
            return None
        live = self.providers.live
        if live and not live.ready and self._put_off < PUT_OFF:  # somebody who suddenly sounds different is worse than nobody
            self._put_off += 1
            return None
        self._put_off = 0
        details = [f"just played: {old.title}", f"next: {new.title} ({new.played_as.genre})"]
        said = await self._intro if talk == "arrival" else await self._perform("break", details)
        voices, used = [], 0.0
        for voice in said:
            if used + voice["seconds"] > LONGEST_TALK_S:
                break
            voices.append({**voice, "after": round(TALK_IN_S + used, 2)})
            used += voice["seconds"] + TALK_LINE_GAP_S
        if not voices:
            return None
        join = await asyncio.to_thread(render_bed, old, change, TALK_IN_S + used + TALK_OUT_S, self.songs_folder)
        join.voices = voices
        return join

    def _switch_to(self, new: StationState, remember: bool = True) -> None:
        if remember:
            self.history = [*self.history[-19:], self.state]
        self.state = new
        self._changed_at = self.clock.now()
        self._call_off()
        everything = [*self.queue, *self.shelf]
        asked_for = [t for t in self.queue if t.requested]
        fitting = [t for t in everything if not t.requested and content_of(t.state) == content_of(new)]
        self.queue = asked_for + fitting[: self._enough()]
        dropped = [t for t in everything if t not in self.queue]
        self.metrics.discarded += sum(t not in self.shelf for t in dropped)
        self.shelf = deque(dropped[:SHELF])
        self.leave_now = self._sound_now() != sound_of(new)
        self._tidy()
        self._wake.set()

    def _enough(self) -> int:
        """How many songs to keep ready. A pause is a chance to get further ahead."""
        return config.PAUSED_BUFFER if self.paused and not self._away else config.BUFFER

    def _ready(self) -> int:
        return sum(not t.requested for t in self.queue)

    def _sound_now(self) -> tuple | None:
        """What the listener is hearing, or is about to."""
        track = self.coming["track"] if self.coming else self.now.track if self.now else None
        return sound_of(track.state) if track and track.source == "new" else None

    def rate(self, track_id: str, choice: str) -> bool:
        """Pick between two versions of a song. If it hasn't aired yet, the winner airs."""
        for i, track in enumerate(self.queue):
            if track.id == track_id and track.other and choice in ("a", "b"):
                self._publish("rating", song=track.title, genre=track.state.genre, choice=choice)
                if choice == "b":
                    track.other.other_tried = True
                    self.queue[i] = track.other
                track.other = None
                self._tidy()
                return True
        return False

    # ---- making songs ----

    async def _produce(self) -> None:
        failures = 0
        while True:
            self._wake.clear()
            settle = self._changed_at + config.COMBINE_S - self.clock.now()
            if settle > 0:  # more corrections may be on their way: make one song for all of them
                await self.clock.sleep(settle)
                continue
            second = None
            if self._ready() >= self._enough():
                # One pair to compare at a time: a busy GPU makes the next correction wait
                second = next((t for t in self.queue if not t.other_tried and t.source == "new" and not t.requested), None) if self.second_versions and not self._away and not any(t.other for t in self.queue) else None
                if second is None:
                    self._write_spares()
                    await self._wake.wait()
                    continue
            try:
                await self._make(second)
                failures = 0
            except NotReady:
                self.music_ready = False
                await self.clock.sleep(3)
            except ProviderError as e:
                if second:
                    second.other_tried = True
                self._failed("music", e)
                await self.clock.sleep(RETRY_S[min(failures, len(RETRY_S) - 1)])
                failures += 1
            finally:
                self.making = None

    async def _make(self, second_of: Track | None) -> None:
        """Make one song, or a second version of one that is waiting."""
        state, seed = self.state, self.rng.randrange(2**31)
        if second_of:
            second_of.other_tried = True
            asked, words, seconds = second_of.played_as, Lyrics(title=second_of.title, text=second_of.lyrics), second_of.analysis.seconds
            band = arrange(asked, self.taste, self.rng)  # the same song by a different band, or there would be nothing to compare
        else:
            urgent = self.leave_now and not self._ready() and self.now.when(self.now.track.analysis.end) - self.air() < SOON_S
            asked = settle_genre(state, self.taste, self.rng, self._recent_genres)
            if self._hold and self._same and state.blend:  # "keep this sound": the same genre stays in front
                asked = blend.led(state, [], self.rng, self._same[0].genre)
            band = arrange(asked, self.taste, self.rng)
            if self._hold and self._same and self._same[0].genre == asked.genre:
                band = self._same[1]
            elif not self._hold and not urgent:
                asked = vary(asked, self.rng)
            limit = config.FIRST_SONG_S if urgent else config.SONG_S[1]
            waiting, self._unused = self._unused, None
            if waiting and waiting[0] == (content_of(state), limit):
                _, asked, band, words, seconds = waiting
            else:
                words, seconds = await self._words(asked, seed, limit, band)
            if not words.text and asked.has_vocals:
                asked = asked.model_copy(update={"station_type": StationType.instrumental})
            if not self._hold and allowed(words.band, asked, band.star):
                band = band.model_copy(update={"words": words.band})
            if asked.genre != state.genre or state.blend:
                self._recent_genres.append(asked.genre)
        self.making = f"{'another take of ' if second_of else ''}{words.title if words.text else asked.genre}"
        self._making_since = time.perf_counter()
        self._publish("making", title=self.making)
        if self.rj == "on" and self._awaited and not self._intro and not second_of:  # by the time the song is ready, so are the words for it
            self._intro = asyncio.create_task(self._perform("arrival", [f"They asked: {self._awaited}", f"The song: {words.title} ({asked.genre})"]))
        started = time.perf_counter()
        for retake in (False, True):
            request = SongRequest(state=asked, seconds=seconds, seed=seed + 7919 * retake, lyrics=words if words.text else None, arrangement=band)
            try:
                song = await self.providers.music.generate(request, self.songs_folder)
            except NotReady:
                if words.text and not second_of:
                    self._unused = ((content_of(state), limit), asked, band, words, seconds)
                raise
            except ProviderError:
                raise
            except Exception as e:  # a bug there is still just a failed song, with the same growing pauses
                raise ProviderError(f"{type(e).__name__}: {e}") from e
            self.music_ready = True
            made_in = time.perf_counter() - started
            try:
                track = await asyncio.to_thread(finish, song, state, asked, words, made_in)
                track.arrangement = band
            except Exception as e:  # an unreadable file is a failed song, not a broken station
                _delete(song.path, song.band)
                raise ProviderError(f"could not read the song: {type(e).__name__}: {e}") from e
            self.metrics.songs_made += 1
            self.metrics.cost_usd += song.cost_usd
            self.metrics.making_s = [*self.metrics.making_s[-199:], round(made_in, 1)]
            reason = problem_with(track, seconds)
            if not reason:
                break
            self.metrics.rejected += 1
            _delete(track.path, track.band)
            self._publish("rejected", title=track.title, why=reason)
            if retake or content_of(state) != content_of(self.state):
                raise ProviderError(f"rejected {track.title}: {reason}")
            if reason == OUT_OF_WORDS:  # the same words again, with less music to fill
                seconds = max(config.SONG_S[0], seconds * 0.8)
        if words.text and not second_of:
            self.book.add((words.title, words.text))
        self._accept(track, second_of)

    def _accept(self, track: Track, second_of: Track | None) -> None:
        if second_of:
            if second_of in self.queue:
                second_of.other = track
            self._publish("buffer", level=len(self.queue))
        elif content_of(track.state) == content_of(self.state):
            self.queue.append(track)
            if self._hold:
                self._hold -= 1
            self._publish("buffer", level=len(self.queue), title=track.title, made_in_s=round(track.made_in_s, 1))
            if self._awaited and self._answers() is track:
                self._publish("ready", id=track.id, title=track.title)
        else:  # the station changed while it was being made
            self.metrics.discarded += 1
            self.shelf.appendleft(track)
            while len(self.shelf) > SHELF:
                self.shelf.pop()
        self._tidy()

    async def _words(self, state: StationState, seed: int, seconds: float, band: Arrangement | None = None) -> tuple[Lyrics, float]:
        """Words no song has had before. When there are none to be had, a station without Gemini goes on without a singer."""
        plain = Lyrics(title=f"{state.genre.capitalize()} no. {self.metrics.songs_made + 1}", text=""), min(seconds, 120)
        if not state.has_vocals:
            return plain
        words = await self._new_words(state, seed, seconds, band)
        if words is None:
            if self.providers.language.name != "rules":
                raise ProviderError("no new lyrics to be had right now")  # a saved song plays, and then we ask again
            return plain
        words = words.model_copy(update={"text": fit(words.text, seconds)})
        solo = config.SOLO_S if state.lead or band and band.star else 0
        return words, min(config.SONG_S[1], min(seconds, natural_length(words.text)) + solo)

    async def _new_words(self, state: StationState, seed: int, seconds: float, band: Arrangement | None) -> Lyrics | None:
        avoid = self.book.titles()
        try:
            for again in range(2):
                words = await self.providers.language.write_lyrics(state, seconds, seed + again, tuple(avoid), band=band.described() if band else "", star=band.star if band else "", taste=self.taste.learnt())
                if not self.book.heard(words):
                    return words
                avoid.append(words.title)
            problem = ProviderError(f"wrote {words.title} again")
        except ProviderError as e:
            problem = e
        if self.providers.language.name != "rules":
            self._failed("language", problem)
        if state.language and self.providers.language.name != "rules":  # everything in stock is in English
            return None
        spare = None if state.topics else self.book.spare(*_manner(state))
        try:
            while not spare:
                words = await self.backup_language.write_lyrics(state, seconds, seed, tuple(avoid))
                if not self.book.heard(words):
                    return words
                avoid.append(words.title)
        except ProviderError:  # all of the stock has been used
            return spare or self.book.spare(*_manner(state))
        return spare

    def _write_spares(self) -> None:
        """With enough songs ready, have some lyrics written for when Gemini is unavailable."""
        if self.providers.language.name == "rules" or not self.state.has_vocals or self._writing and not self._writing.done():
            return
        if sum(s.get("comedy") == _manner(self.state)[0] for s in self.book.spares) < SPARES:
            self._writing = asyncio.create_task(self._write_spare())

    async def _write_spare(self) -> None:
        """One each time, so that the songs themselves always come first."""
        state = settle_genre(self.state, self.taste, self.rng, self._recent_genres).model_copy(update={"topics": (), "lyric_style": (), "language": "", "clean_mode": True})
        try:
            words = await self.providers.language.write_lyrics(state, config.SONG_S[1], self.rng.randrange(2**31), tuple(self.book.titles()))
            self.book.put_by(words, *_manner(state))
        except ProviderError:
            pass  # it wasn't urgent

    def _before_the_songbook(self) -> list[tuple[str, str]]:
        """What this radio made before it kept a songbook: only the titles are known. And the words of every saved song."""
        songs = {}
        try:
            for line in (self.folder / "log.jsonl").read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                if event.get("kind") == "buffer" and event.get("title"):
                    songs[event["title"]] = ""
        except (OSError, ValueError, AttributeError):
            pass
        return [*songs.items(), *((s.title, s.lyrics) for s in self.library.everything if s.lyrics)]

    # ---- playing ----

    async def _play(self) -> None:
        while True:
            await self.clock.sleep(TICK_S)
            if self.paused:
                continue
            if self._listeners:
                self._alone_since = None
            elif self._alone_since is None:
                self._alone_since = self.clock.now()
            elif self.clock.now() - self._alone_since > AWAY_S:
                self.pause()
                self._away = True
                continue
            self._measure()
            t = self.air()
            if self.coming:
                if t >= self.coming["at"]:
                    self._change_over()
                continue
            position = self.now.position(t)
            next_up = self._next_up(position)
            if next_up:
                self._prepare(next_up, position)
            p = self._prepared
            if p is None or position < p.change.out_at - LEAD_S:
                continue
            if p.task.done() or position > p.change.out_at - 1:  # give slow talkers until the last second
                self._commit(p)

    def _next_up(self, position: float) -> Track | None:
        """What should follow this song, or None if it's too early to say."""
        if self.queue:
            return self.queue[0]
        if position < last_exit(self.now.track.analysis) - LEAD_S - DECIDE_S:
            return None  # a new song may still be ready in time
        return self._saved_track()

    def _prepare(self, track: Track, position: float) -> None:
        """Plan the change and prepare any talking, unless that is already under way."""
        old, p = self.now.track, self._prepared
        asked_for = bool(self._awaited and self._intro and track.source == "new" and content_of(track.state) == content_of(self.state))
        talk = "arrival" if asked_for else "break" if self.rj == "on" and self._until_talk <= 1 else None
        key = (old.id, track.id, self.now.cue, talk == "arrival")
        soonest = position + LEAD_S
        if p:
            if p.key == key:
                return
            if p.change.out_at < soonest and p.key[0] == old.id and (p.track in self.queue or p.track.source == "saved"):
                return  # the next song is as good as agreed
            p.task.cancel()
        make = plan_talk if talk else partial(plan_fade, fade_s=self.crossfade_s)
        change = make(old.analysis, track.analysis)
        if change.out_at < soonest:
            change = make(old.analysis, track.analysis, leave_after=soonest)
        self._prepared = Prepared(key, track, change, asyncio.create_task(self._make_join(old, track, change, talk)), talk)

    def _commit(self, p: Prepared) -> None:
        """Tell the players what is next. From here it will happen, whatever else changes."""
        self._prepared = None
        track, made = p.track, None
        if not p.task.done():
            p.task.cancel()
        elif not p.task.cancelled():
            if error := p.task.exception():
                self._failed("join", error)
            else:
                made = p.task.result()
        if made is None and p.talk:  # not ready in time: an ordinary crossfade instead
            p.change = plan_fade(self.now.track.analysis, track.analysis, fade_s=self.crossfade_s)
        at = max(self.air(), self.now.when(p.change.out_at))
        self._until_talk = self.rng.choice(TALK_EVERY) if made and p.talk == "break" else max(1, self._until_talk - 1)
        self._take(track)
        self.coming = {"track": track, "change": p.change, "at": at, "join": made}
        self._heard_change(track, at + (made.seconds if made else 0))
        self._publish("next", **self._coming_public())
        if made:
            self._talk.extend(f"{v['host']}: {v['text']}" for v in made.voices)
        self._wake.set()

    def _take(self, track: Track) -> None:
        """This song is up next: out of the line-up."""
        if track in self.queue:
            self.queue.remove(track)
        if track.source == "saved":
            self._recent_saved.append(track.saved_as)
        if track.requested or track.source == "new" and sound_of(track.state) == sound_of(self.state):
            self.leave_now = False
        if track.source == "new" and content_of(track.state) == content_of(self.state):
            self._awaited = self._intro = None

    def _heard_change(self, track: Track, at: float) -> None:
        """Note how long corrections took to be heard."""
        for c in self.corrections:
            if c.audible_s is None and track.source == "new" and c.sound == sound_of(track.state):
                c.audible_s = round(self.clock.now() + at - self.air() - c.at, 1)
                self._publish("correction_audible", text=c.text, seconds=c.audible_s)

    def _coming_public(self) -> dict:
        c = self.coming
        return {"track": c["track"].public(), "change": c["change"].model_dump(), "at": self._wall(c["at"]),
                "join": c["join"].public() if c["join"] else None, "voices": c["join"].voices if c["join"] else []}

    def _change_over(self) -> None:
        c, self.coming = self.coming, None
        self.played.append(self.now.track)
        self.now = Playing(c["track"], c["at"] + (c["join"].seconds if c["join"] else 0), c["change"].in_at, c["join"], self._cue, max(c["change"].fade_s, 0.3))
        self._count_play(self.now.track)
        self._publish("now", track=self.now.track.public(), change=c["change"].why)
        self._tidy()

    def _count_play(self, track: Track) -> None:
        self.metrics.songs_played += 1
        self.metrics.saved_played += track.source == "saved"
        self._last_tick = self.air()

    def _measure(self) -> None:
        """Dead air is any moment when the current song has already run out."""
        t = self.air()
        gone, self._last_tick = t - self._last_tick, t
        level = len(self.queue)
        self.metrics.buffer_seconds[level] = self.metrics.buffer_seconds.get(level, 0) + gone
        ended = self.now.when(self.now.track.analysis.end)
        if t > ended:
            self.metrics.dead_air_s += min(gone, t - ended)

    def _saved_track(self) -> Track:
        """The closest saved song, for when nothing new is ready. Never the one that's already on."""
        on_now = [self.now.track.saved_as] if self.now else []
        lately = {plain_title(t.title) for t in [*self.played, *([self.now.track] if self.now else [])]} | {plain_title(s.title) for s in self.library.everything if s.file in self._recent_saved}
        copies = [s.file for s in self.library.everything if plain_title(s.title) in lately]  # a kept copy of a song is the same song
        return self._as_track(self.library.pick_fallback(self.state, [*self._recent_saved, *on_now, *copies], self.rng, self._fondness))

    def _fondness(self, s: SavedTrack) -> float:
        """-1 to 1. A thumbs down on this very song settles it."""
        said = self.taste.said(s.file)
        return -1 if said is False else self.taste.of(self._as_track(s).features)

    def _opening(self) -> Track:
        """The song somebody switches on to: a different one every time."""
        before = [f for f in self._remembered().get("starts", []) if isinstance(f, str)]
        s = self.library.pick_opening(self.state, before, self.rng, self._fondness)
        self._remember(starts=[*before, s.file][-STARTS_REMEMBERED:])
        return self._as_track(s)

    def _as_track(self, s: SavedTrack) -> Track:
        played_as = StationState(genre=s.genre, bpm=s.bpm, key=s.key, instruments=tuple(s.instruments), moods=tuple(s.moods),
                                 station_type=StationType.unhinged if s.comedy else StationType.vocal if s.vocals else StationType.instrumental)
        arrangement = None
        try:
            played_as = StationState(**s.station) if s.station else played_as
            arrangement = Arrangement(**s.arrangement) if s.arrangement else None
        except ValueError:
            pass  # saved by another version
        return Track(id=re.sub(r"\W+", "_", Path(s.file).name), title=s.title, path=s.path, analysis=self.library.analysis[s.file], state=played_as,
                     played_as=played_as, source="saved", lyrics=s.lyrics, band=s.band, kept=s.title if s.kept else None, saved_as=s.file, liked=self.taste.said(s.file), arrangement=arrangement)

    # ---- files, events and numbers ----

    def tracks(self) -> dict[str, Track]:
        """Every song a player could still ask for."""
        out = [self.now.track if self.now else None, self.coming["track"] if self.coming else None, *self.queue, *self.shelf, *self.played]
        out += [t.other for t in out if t and t.other]
        return {t.id: t for t in out if t}

    def joins(self) -> list[Join]:
        waiting = [self.coming["join"]] if self.coming else []
        task = self._prepared.task if self._prepared else None
        if task and task.done() and not task.cancelled() and not task.exception():
            waiting.append(task.result())
        return [j for j in [self.now.join if self.now else None, *waiting] if j]

    def audio_file(self, id_: str) -> Path | None:
        """The file behind an address players were given."""
        if track := self.tracks().get(id_):
            return track.path
        return self._speech.get(id_) or next((g.path for g in self.joins() if g.id == id_), None)

    def _tidy(self) -> None:
        """Delete songs nobody can ask for any more."""
        while len(self.shelf) > SHELF:
            self.shelf.pop()
        wanted = {p for t in self.tracks().values() for p in (t.path, t.band)} | {g.path for g in self.joins()}
        for path in self.songs_folder.glob("*.flac"):
            # Anything younger than this may still be on its way in: a slow computer needs a while to listen to a song and time its words
            if path not in wanted and time.time() - path.stat().st_mtime > UNFINISHED_S:
                try:
                    path.unlink()
                except OSError:
                    pass  # still being sent to a player: next time

    def subscribe(self) -> asyncio.Queue:
        q = asyncio.Queue(maxsize=200)
        self._listeners.add(q)
        if self._away:  # welcome back
            self.resume()
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._listeners.discard(q)

    def is_listening(self, q: asyncio.Queue) -> bool:
        return q in self._listeners

    def _failed(self, what: str, error: Exception) -> None:
        self.metrics.failures += 1
        self._publish("problem", text=f"{what}: {error}")

    def _publish(self, kind: str, **data) -> None:
        event = {"kind": kind, "time": self.clock.wall(self.clock.now()), "paused": self.paused, **data}
        if kind in SIGNED and (friend := FRIEND.get()):
            event["by"] = friend[1]
        for q in list(self._listeners):
            if q.full():
                self._listeners.discard(q)  # a player that stopped reading: it will reconnect
            else:
                q.put_nowait(event)
        if kind in ("speech", "caption"):  # dozens a sentence, and the finished lines are logged anyway
            return
        log = self.folder / "log.jsonl"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            if log.exists() and log.stat().st_size > LOG_LIMIT_BYTES:
                log.replace(log.with_suffix(".old.jsonl"))
            brief = {k: ({"id": v["id"], "title": v["title"]} if k == "track" else v) for k, v in event.items()}
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(brief, ensure_ascii=False) + "\n")
        except OSError:
            pass  # a full disk or locked log must not stop the music

    def _ready_now(self) -> dict | None:
        """The song the listener is waiting for, once it only waits for this one to end."""
        track = self._answers() if self._awaited and not self.coming else None
        return {"id": track.id, "title": track.title} if track else None

    def snapshot(self) -> dict:
        """Everything a player needs to join in."""
        return {"kind": "snapshot", "time": self.clock.wall(self.clock.now()), "state": self.state.model_dump(mode="json"),
                "now": {"track": self.now.track.public(), "began": self._wall(self.now.began), "in_at": self.now.in_at, "cue": self.now.cue, "fade_s": self.now.fade_s,
                        "join": self.now.join.public() if self.now.join else None},
                "crossfade_s": self.crossfade_s, "live": bool(self.providers.live and self.providers.live.ready), "gemini": self.providers.language.name != "rules", "awaited": self._awaited, "ready": self._ready_now(), "two_takes": self.second_versions, "holding": self._hold > 0,
                "taste": {**self.taste.learnt(), "ratings": len(self.taste.ratings)}, "voices": {n: [{"id": i, "about": t.about, "samples": t.voices} for i, t in tones.items()] for n, tones in hosts.TONES.items()}, "accents": hosts.ACCENTS, "rj": self.rj,
                "stations": [s.model_dump(mode="json", exclude={"revision"}) for s in self.stations.all], "paused": self.paused, "hello": self.hello, "hosts": [{"name": h.name, "style": h.style, "tone": h.tone, "accent": h.accent} for h in self.rjs],
                "saved": [{"title": x.title, "genre": x.genre, "kept": x.kept} for x in self.library.everything],
                "next": self._coming_public() if self.coming else None, "queue": [t.public() for t in self.queue],
                "making": self.making, "music_ready": self.music_ready, "can_undo": bool(self.history), "metrics": self.numbers()}

    def numbers(self) -> dict:
        m, done = self.metrics, [c for c in self.corrections if c.audible_s is not None]

        def mid(values):
            return round(sorted(values)[len(values) // 2], 2) if values else None

        return {"songs_played": m.songs_played, "saved_played": m.saved_played, "songs_made": m.songs_made, "discarded": m.discarded,
                "rejected": m.rejected, "failures": m.failures, "dead_air_s": round(m.dead_air_s, 1), "cost_usd": round(m.cost_usd, 4),
                "making_s": mid(m.making_s), "corrections": len(self.corrections), "rj_reply_s": mid([c.ack_s for c in self.corrections]),
                "rj_voice_s": mid(self.voice_s),
                "change_audible_s": mid([c.audible_s for c in done]), "buffer": len(self.queue),
                "buffer_seconds": {k: round(v) for k, v in sorted(m.buffer_seconds.items())}}


def _delete(*paths: Path | None) -> None:
    for path in paths:
        if path:
            path.unlink(missing_ok=True)


def sentences(text: str) -> list[str]:
    """Split a reply so its first sentence can be heard while the rest is being spoken. Very short ones stay together."""
    out: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+", text.strip()):
        if out and len(out[-1]) < 25:
            out[-1] += " " + part
        elif part:
            out.append(part)
    return out


def _read(path: Path):
    audio, rate = sf.read(path, always_2d=True, dtype="float32")
    if rate != RATE:
        raise ValueError(f"expected {RATE}Hz, got {rate}")
    return audio


async def _hang_up(task: asyncio.Task) -> None:
    try:
        await (await task).close()
    except ProviderError:
        pass


def _band(track: Track):
    """The song without its singer. None if that isn't known."""
    if track.band and track.band.exists():
        return _read(track.band)
    return None if track.played_as.has_vocals else _read(track.path)


def render_bed(old: Track, change: Transition, seconds: float, folder: Path) -> Join:
    """Runs in a thread."""
    audio = bed(_read(old.path), _band(old), old.analysis, change.out_at, seconds)
    path = folder / f"join_{uuid.uuid4().hex}.flac"
    sf.write(path, audio.clip(-1, 1), RATE)
    return Join(path.stem, path, len(audio) / RATE)


def finish(song: GeneratedSong, state: StationState, asked: StationState, words: Lyrics, made_in: float) -> Track:
    """Clean up a new song and measure it. Runs in a thread."""
    strength = 1.0 if asked.genre in HARSH_GENRES else 0.3
    audio = soften(_read(song.path), strength)
    a = analyse(audio, asked.bpm, asked.has_vocals, [LyricLine(**x) for x in song.lyric_lines], song.vocal_db, song.true_vocal_spans)
    a.parts = song.parts
    sf.write(song.path, audio.clip(-1, 1), RATE)
    if song.band:
        sf.write(song.band, soften(_read(song.band), strength).clip(-1, 1), RATE)
    return Track(id=song.path.stem, title=words.title, path=song.path, analysis=a, state=state, played_as=asked, lyrics=words.text,
                 made_in_s=made_in, band=song.band)
