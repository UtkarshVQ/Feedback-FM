"""The station: keeps songs ready, plays them back to back, and reacts to the listener.

Two loops share one GPU-bound queue:
  _produce  makes the next songs, one at a time, for the newest version of the station
  _play     decides what plays when. It owns the clock; players just follow along

A correction never stops the music. The current song carries on until the first song
with the new sound is ready, then we leave it at the next break in the singing.

Songs are joined in one of three ways, all prepared in the background:
  a crossfade, which players do themselves
  a blend, where both bands play together for a while (experimental: app/glide.py)
  a talk segment every two or three songs: the band carries on quietly under the RJs

The listener's own next, back and seek are immediate, with a short crossfade.
Pausing stops the station's own time, not the making of songs.
"""

import asyncio
import json
import math
import random
import re
import time
import uuid
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

import soundfile as sf

from . import config, glide, hosts
from .analysis import LyricLine, SongAnalysis, analyse
from .audio import RATE, soften
from .genres import NOTE_NAMES
from .library import Library, SavedTrack
from .lyrics import fit, natural_length
from .models import Context, GeneratedSong, Interpretation, Line, Lyrics, SongRequest, StationState, StationType
from .providers.base import NotReady, ProviderError
from .providers.mock_language import MockLanguage
from .safety import problem
from .state import apply_patch
from .providers.voices import plain
from .titles import match_title
from .transitions import Transition, last_exit, plan, plan_fade, plan_talk

LEAD_S = 4.0            # players get this much notice of the next song, to load it
TICK_S = 0.2
RENDER_S = 8.0          # allow this long to make a blend (it usually takes 3 or 4)
CROSSFADE_S = 4.0
SKIP_FADE_S = 1.2       # when the listener skips
SEEK_FADE_S = 0.06
CUT_S = 0.35            # notice players get of a skip or a seek
BACK_S = 4.0            # "back" within this much of the start means the song before, later it means this one again
TALK_EVERY = (2, 3)     # songs between talk segments
TALK_IN_S = 1.2         # the band gets this long to step back before the RJ speaks
TALK_OUT_S = 0.5        # and the next song starts this long after the last word
TALK_LINE_GAP_S = 0.12
LONGEST_TALK_S = 45
KEEP_SPEECH = 20
AWAY_S = 60             # with no page open for this long, pause: songs nobody hears only heat up the GPU
MIN_PLAY_S = 20.0       # a correction never cuts a song shorter than this: a few seconds of a song sounds like a mistake
SHELF = 4               # discarded songs kept in case of an undo
KEEP_PLAYED = 6         # finished songs kept on disk, to go back to
RETRY_S = (2, 5, 15, 30)
LOG_LIMIT_BYTES = 5_000_000
HARSH_GENRES = {"drum and bass", "heavy drum and bass"}  # busy drums: soften these fully
HOLD_AFTER_LIKE = 3     # songs to stay close after "more like this"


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
    kept: str | None = None     # its title in the listener's collection
    saved_as: str = ""          # its file in the library, for saved songs

    def public(self) -> dict:
        a = self.analysis
        return {"id": self.id, "title": self.title, "url": f"/audio/{self.id}", "source": self.source, "genre": self.played_as.genre,
                "seconds": a.end, "gain": a.gain, "bpm": a.bpm, "bpm_confidence": a.bpm_confidence, "key": a.key,
                "key_confidence": a.key_confidence, "asked_bpm": self.played_as.bpm, "asked_key": self.played_as.key,
                "vocals": a.vocals, "lines": [x.model_dump() for x in a.lyrics],
                "saved": self.kept is not None, "requested": self.requested,
                "other": {"id": self.other.id, "url": f"/audio/{self.other.id}"} if self.other else None}


@dataclass
class Playing:
    track: Track
    began: float      # station time when the song was at in_at
    in_at: float
    glide: "Join | None" = None  # what led into it
    cue: int = 0                  # changes when the listener jumps: players must jump too
    fade_s: float = 0.3

    def position(self, t: float) -> float:
        return self.in_at + max(0.0, t - self.began)

    def when(self, position: float) -> float:
        return self.began + position - self.in_at


@dataclass
class Join:
    """Audio that plays between two songs: a blend, or the music under a talk segment."""
    id: str
    path: Path
    seconds: float
    voices: list[dict] = field(default_factory=list)  # what the RJs say over it

    def public(self) -> dict:
        return {"id": self.id, "url": f"/audio/{self.id}", "seconds": self.seconds, "talk": bool(self.voices)}


@dataclass
class Prepared:
    """The next change, worked out and rendered ahead of time."""
    key: tuple
    track: Track
    change: Transition
    task: asyncio.Task  # makes the Join, or None for a plain crossfade
    talk: bool = False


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
    return (state.genre, state.bpm, state.key, state.moods, state.instruments, state.exclusions, state.station_type, state.clean_mode, state.sound)


def content_of(state: StationState) -> tuple:
    return (*sound_of(state), state.topics, state.lyric_style)


def vary(state: StationState, rng: random.Random) -> StationState:
    """Small steps in tempo and key, so an hour of radio isn't one long song. All stay blendable."""
    note, mode = state.key.split()
    step = rng.choice([0, 0, 5, 7])  # same key, or a neighbour
    flats = {"C#": "Db", "D#": "Eb", "G#": "Ab", "A#": "Bb"}
    sharp = {v: k for k, v in flats.items()}.get(note, note)
    moved = NOTE_NAMES[(NOTE_NAMES.index(sharp) + step) % 12] if sharp in NOTE_NAMES else note
    return state.model_copy(update={"bpm": round(state.bpm * rng.uniform(0.98, 1.02)),
                                    "key": f"{flats.get(moved, moved) if step else note} {mode}"})


def problem_with(track: Track, asked_s: float) -> str | None:
    """Songs not worth airing."""
    a = track.analysis
    if a.end - a.start < min(30, asked_s * 0.5):
        return "mostly silent"
    if track.played_as.has_vocals and a.vocal_confidence > 0 and sum(y - x for x, y in a.vocals) < 5:
        return "nobody is singing"
    if track.played_as.has_vocals and a.looping > 0.9:
        return "stuck in a loop"
    return None


class Station:
    def __init__(self, providers: config.Providers, folder: Path = config.DATA, state: StationState | None = None,
                 clock: Clock | None = None, seed: int | None = None, second_versions: bool = True,
                 rjs: list[hosts.Host] | None = None, transition: Literal["crossfade", "blend"] | None = None):
        self.providers, self.clock, self.state = providers, clock or Clock(), state or StationState()
        self.folder, self.songs_folder = folder, folder / "songs"
        self.library, self.backup_language = Library(kept_folder=folder / "saved"), MockLanguage()
        self.speech_folder, self.rjs = folder / "speech", rjs or hosts.chosen_hosts()
        self.transition = transition or self._remembered().get("transition", "crossfade")
        self.rng, self.second_versions = random.Random(seed), second_versions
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
        self._changed_at = -math.inf
        self._recent_titles: deque[str] = deque(maxlen=8)
        self._recent_saved: deque[str] = deque(maxlen=5)
        self._wake = asyncio.Event()
        self._talking = asyncio.Lock()
        self._listeners: set[asyncio.Queue] = set()
        self._tasks: list[asyncio.Task] = []
        self._until_talk = self.rng.choice(TALK_EVERY)
        self._cue = 0
        self._paused_at: float | None = None
        self._paused_total = 0.0
        self._away = False                   # paused because nobody was listening
        self._alone_since: float | None = None
        self._prepared: Prepared | None = None
        self._speech: dict[str, Path] = {}   # newest last
        self._speaking: asyncio.Task | None = None
        self._talk: deque[str] = deque(maxlen=16)  # the conversation, for the RJ's memory
        self.hello: list[dict] = []          # played when somebody switches the radio on
        self.voice_s: list[float] = []       # from a message arriving to the RJ's first word being ready

    # ---- starting and stopping ----

    async def start(self) -> None:
        self.songs_folder.mkdir(parents=True, exist_ok=True)
        for old in [*self.songs_folder.glob("*.flac"), *self.speech_folder.glob("*.wav")]:  # left from the last run, nothing points to them any more
            old.unlink(missing_ok=True)
        t = self.air()
        first = self._saved_track()
        self._recent_saved.append(first.saved_as)
        self.now = Playing(first, t, first.analysis.start)
        self._count_play(first)
        welcome = await self.backup_language.talk("welcome", self.state, [], self.rng.randrange(10**6), self.context())
        self._publish("rj", lines=self._said(welcome))
        self._tasks = [asyncio.create_task(self._say_hello(welcome)), asyncio.create_task(self._forever(self._play)), asyncio.create_task(self._forever(self._produce))]

    async def stop(self) -> None:
        tasks = [*self._tasks, self._speaking, *([self._prepared.task] if self._prepared else [])]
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
        """Handle a message: work out what it means, answer, and change the station."""
        heard_at, wall = self.clock.now(), time.perf_counter()
        self.hush()
        self._mm_hm()
        async with self._talking:
            context = self.context()
            try:
                meaning = await self.providers.language.interpret(text, self.state, context)
            except ProviderError as e:
                self._failed("language", e)
                meaning = await self.backup_language.interpret(text, self.state, context)
            changes, notes, override = self._act_on(meaning)
            if meaning.replies and not override:
                lines = meaning.replies
            elif override:
                lines = [Line(host=self.rjs[0].name, text=override)]
            else:
                lines = await self.backup_language.talk("change" if changes else "unclear", self.state, changes or notes, self.rng.randrange(10**6), context)
            ack_s = round(time.perf_counter() - wall, 3)
            if changes and self._sound_now() != sound_of(self.state):
                self.corrections.append(Correction(heard_at, text, sound_of(self.state), ack_s))
            self._talk.append(f"Listener: {text}")
            reply = {"text": text, "changes": changes, "notes": notes, "lines": self._said(lines), "ack_s": ack_s, "understood_by": meaning.source,
                     "revision": self.state.revision}
            self._publish("heard", **reply)
            self._speaking = asyncio.create_task(self._speak(lines, wall))
            return reply

    def _act_on(self, meaning: Interpretation) -> tuple[list[str], list[str], str | None]:
        """Do what was asked. Returns the changes, any notes, and what the RJ must say (if not up to them)."""
        spoken, notes, changes = None, list(meaning.notes), []
        if meaning.action:
            spoken, certain = self._do(meaning.action, meaning.target)
            if meaning.replies and certain:  # the AI already has something better to say
                spoken = None
        new, changes = apply_patch(self.state, self._safe(meaning, notes))
        if changes:
            if meaning.action != "more_like_this":
                self._hold = 0
            leaving = self.leave_now
            self._switch_to(new)
            if meaning.action == "more_like_this":
                self.leave_now = leaving
        return changes, notes, spoken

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
            self._hold = math.inf
            return "Noted. Nobody touches anything.", True
        if action == "more_like_this":
            liked = self.now.track.played_as
            self._switch_to(liked.model_copy(update={"revision": self.state.revision + 1, "topics": self.state.topics,
                                                     "clean_mode": self.state.clean_mode, "lyric_style": self.state.lyric_style}))
            self._hold = HOLD_AFTER_LIKE
            self.leave_now = False  # they like this one: let it play
            return f"More like {self.now.track.title}, then.", True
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
        if action == "host":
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
        if self.now.glide and self.now.began - self.air() > CUT_S:  # it's already on its way in: skip the talking
            return self._cut_to(self.now.track, self.now.in_at)
        track = self.coming["track"] if self.coming else self.queue[0] if self.queue else self._saved_track()
        self._forget_plans()
        self.played.append(self.now.track)
        self._take(track)
        self._cut_to(track, track.analysis.start, SKIP_FADE_S)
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
        self._cut_to(before, before.analysis.start, SKIP_FADE_S)
        self._tidy()

    def seek(self, track_id: str, position: float) -> bool:
        """Move around in the song that's playing."""
        a = self.now.track.analysis
        if self.now.track.id != track_id:
            return False
        self._forget_plans()
        self._cut_to(self.now.track, min(max(position, a.start), max(a.start, a.end - 1)))
        return True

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

    def set_transition(self, kind: Literal["crossfade", "blend"]) -> None:
        self.transition = kind
        if self._prepared and not self._prepared.talk:
            self._prepared.task.cancel()
            self._prepared = None
        self._remember(transition=kind)
        self._publish("transition", transition=kind)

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

    def save(self, track_id: str) -> str | None:
        """Keep a song for good. Returns its title in the collection."""
        track = self.tracks().get(track_id)
        if track is None:
            return None
        if track.kept is None:
            p = track.played_as
            saved = self.library.keep(track.path, track.band, track.analysis, title=track.title, genre=p.genre, bpm=p.bpm, key=p.key,
                                      instruments=list(p.instruments), moods=list(p.moods), vocals=p.has_vocals, lyrics=track.lyrics,
                                      comedy=p.station_type is StationType.unhinged, clean=not problem(track.lyrics, clean=True, lyrics=True))
            track.kept = saved.title
            self._publish("saved", title=saved.title)
        return track.kept

    def unsave(self, title: str) -> bool:
        done = self.library.forget(title)
        for t in self.tracks().values():
            if t.kept == title:
                t.kept = None
        return done

    def request(self, title: str) -> tuple[str, bool]:
        """Play a song somebody asked for by name, now."""
        found = match_title(title, self.song_titles())
        if found is None:
            return "I don't have that one. I can only play songs I've made or you've saved.", False
        if found == self.now.track.title and not self.coming:
            return f"{found} is on right now. Listen closer.", True
        if self.coming and found == self.coming["track"].title:
            return f"{found} is already on its way.", True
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

    def song_titles(self) -> list[str]:
        """Every song that can be asked for by name."""
        now = [self.now.track.title] if self.now else []
        ours = [*now, *(t.title for t in [*self.queue, *self.played, *self.shelf]), *(t.title for t in self.library.everything)]
        return list(dict.fromkeys(ours))

    def set_hosts(self, names: list[str], styles: dict[str, str] | None = None) -> None:
        styles = {**{h.name.lower(): h.style for h in self.rjs}, **(styles or {})}
        chosen = [n for n in hosts.HOSTS if n in names] or ["rakim"]
        self.rjs = [hosts.with_style(hosts.HOSTS[n], styles.get(n, hosts.HOSTS[n].style)) for n in chosen]
        self._publish("hosts", names=[h.name for h in self.rjs])

    # ---- the RJ's voice ----

    def context(self) -> Context:
        return Context(hosts=[(h.name, h.style, h.about) for h in self.rjs], playing=self.now.track.title if self.now else "",
                       queue=[t.title for t in self.queue], songs=self.song_titles() if self.now else [], talk=list(self._talk), paused=self.paused)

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
        if self._speaking and not self._speaking.done():
            self._speaking.cancel()
        self._publish("hush")

    async def _voice(self, line: Line, urgent: bool = True) -> dict:
        """Turn a line into sound. The result is what players need to play it."""
        host = next((h for h in [*self.rjs, *hosts.HOSTS.values()] if h.name == line.host), self.rjs[0])
        speech = await self.providers.speech.speak(line.text, self.speech_folder, host, urgent)
        self._speech[speech.path.stem] = speech.path
        keep = {x["id"] for x in [*self.hello, *(v for j in self.joins() for v in j.voices)]}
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

    async def _say_hello(self, lines: list[Line]) -> None:
        try:
            self.hello = [await self._voice(x) for x in lines]
        except ProviderError as e:
            self._failed("speech", e)

    async def _make_join(self, old: Track, new: Track, change: Transition, talk: bool) -> Join | None:
        """The sound between two songs, or None for a plain crossfade."""
        if not talk:
            return await asyncio.to_thread(render_blend, old, new, change, self.songs_folder) if change.bars else None
        details = [f"just played: {old.title}", f"next: {new.title} ({new.played_as.genre})"]
        ask = ("break", self.state, details, self.rng.randrange(10**6), self.context())
        try:
            lines = await self.providers.language.talk(*ask)
        except ProviderError as e:
            self._failed("language", e)
            lines = await self.backup_language.talk(*ask)
        voices, used = [], 0.0
        for line in lines:
            voice = await self._voice(line, urgent=False)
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
                second = next((t for t in self.queue if not t.other_tried and t.source == "new" and not t.requested), None) if self.second_versions and not self._away else None
                if second is None:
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
        else:
            urgent = self.leave_now and not self._ready()
            asked = state if self._hold or urgent else vary(state, self.rng)
            words, seconds = await self._words(state, seed, config.FIRST_SONG_S if urgent else config.SONG_S[1])
        self.making = f"{'another take of ' if second_of else ''}{words.title if words.text else state.genre}"
        self._publish("making", title=self.making)
        started = time.perf_counter()
        request = SongRequest(state=asked, seconds=seconds, seed=seed, lyrics=words if words.text else None)
        try:
            song = await self.providers.music.generate(request, self.songs_folder)
        except ProviderError:
            raise
        except Exception as e:  # a bug there is still just a failed song, with the same growing pauses
            raise ProviderError(f"{type(e).__name__}: {e}") from e
        self.music_ready = True
        made_in = time.perf_counter() - started
        try:
            track = await asyncio.to_thread(finish, song, state, asked, words, made_in)
        except Exception as e:  # an unreadable file is a failed song, not a broken station
            _delete(song.path, song.band)
            raise ProviderError(f"could not read the song: {type(e).__name__}: {e}") from e
        self.metrics.songs_made += 1
        self.metrics.cost_usd += song.cost_usd
        self.metrics.making_s = [*self.metrics.making_s[-199:], round(made_in, 1)]
        if reason := problem_with(track, seconds):
            self.metrics.rejected += 1
            _delete(track.path, track.band)
            raise ProviderError(f"rejected {track.title}: {reason}")
        self._accept(track, second_of)

    def _accept(self, track: Track, second_of: Track | None) -> None:
        if second_of:
            if second_of in self.queue:
                second_of.other = track
            self._publish("buffer", level=len(self.queue))
        elif content_of(track.state) == content_of(self.state):
            self.queue.append(track)
            self._recent_titles.append(track.title)
            if self._hold:
                self._hold -= 1
            self._publish("buffer", level=len(self.queue), title=track.title, made_in_s=round(track.made_in_s, 1))
        else:  # the station changed while it was being made
            self.metrics.discarded += 1
            self.shelf.appendleft(track)
            while len(self.shelf) > SHELF:
                self.shelf.pop()
        self._tidy()

    async def _words(self, state: StationState, seed: int, seconds: float) -> tuple[Lyrics, float]:
        if not state.has_vocals:
            return Lyrics(title=f"{state.genre.capitalize()} no. {self.metrics.songs_made + 1}", text=""), min(seconds, 120)
        ask = (state, seconds, seed, tuple(self._recent_titles))
        try:
            words = await self.providers.language.write_lyrics(*ask)
        except ProviderError as e:
            self._failed("language", e)
            words = await self.backup_language.write_lyrics(*ask)
        words = words.model_copy(update={"text": fit(words.text, seconds)})
        return words, min(seconds, natural_length(words.text))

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
            if p.task.done() or position > p.change.out_at - 1:  # give a slow glide until the last second
                self._commit(p)

    def _next_up(self, position: float) -> Track | None:
        """What should follow this song, or None if it's too early to say."""
        if self.queue:
            return self.queue[0]
        if position < last_exit(self.now.track.analysis) - LEAD_S - 4 * RENDER_S:
            return None  # a new song may still be ready in time
        return self._saved_track()

    def _prepare(self, track: Track, position: float) -> None:
        """Plan the change and start making its glide, unless that is already under way."""
        old, p = self.now.track, self._prepared
        urgent = self.leave_now and (track.source == "new" or track.requested)
        key = (old.id, track.id, urgent, self.now.cue)
        blend = self.transition == "blend"
        soonest = position + LEAD_S + (RENDER_S if blend else 0)
        if p:
            if p.key == key:
                return
            if p.change.out_at < soonest and p.key[0] == old.id and (p.track in self.queue or p.track.source == "saved"):
                return  # the next song is as good as agreed
            p.task.cancel()
        talk = self._until_talk <= 1 and not urgent
        make = plan_talk if talk else plan if blend else plan_fade
        change = make(old.analysis, track.analysis)
        if urgent:
            change = make(old.analysis, track.analysis, leave_after=max(soonest, self.now.in_at + MIN_PLAY_S))
        elif change.out_at < soonest:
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
        if made is None and (p.talk or p.change.bars):  # not ready in time: an ordinary crossfade instead
            p.change = plan_fade(self.now.track.analysis, track.analysis, leave_after=p.change.out_at if p.key[2] else None)
        at = max(self.air(), self.now.when(p.change.out_at))
        self._until_talk = self.rng.choice(TALK_EVERY) if made and made.voices else self._until_talk - 1
        self._take(track)
        self.coming = {"track": track, "change": p.change, "at": at, "glide": made}
        # In a blend the new band takes over halfway
        self._heard_change(track, at + (0 if not made else made.seconds if made.voices else made.seconds / 2))
        self._publish("next", **self._coming_public())
        if made and made.voices:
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

    def _heard_change(self, track: Track, at: float) -> None:
        """Note how long corrections took to be heard."""
        for c in self.corrections:
            if c.audible_s is None and track.source == "new" and c.sound == sound_of(track.state):
                c.audible_s = round(self.clock.now() + at - self.air() - c.at, 1)
                self._publish("correction_audible", text=c.text, seconds=c.audible_s)

    def _coming_public(self) -> dict:
        c = self.coming
        return {"track": c["track"].public(), "change": c["change"].model_dump(), "at": self._wall(c["at"]), "crossfade_s": CROSSFADE_S,
                "glide": c["glide"].public() if c["glide"] else None, "voices": c["glide"].voices if c["glide"] else []}

    def _change_over(self) -> None:
        c, self.coming = self.coming, None
        self.played.append(self.now.track)
        self.now = Playing(c["track"], c["at"] + (c["glide"].seconds if c["glide"] else 0), c["change"].in_at, c["glide"], self._cue)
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
        return self._as_track(self.library.pick_fallback(self.state, [*self._recent_saved, *on_now]))

    def _as_track(self, s: SavedTrack) -> Track:
        played_as = StationState(genre=s.genre, bpm=s.bpm, key=s.key, instruments=tuple(s.instruments), moods=tuple(s.moods),
                                 station_type=StationType.unhinged if s.comedy else StationType.vocal if s.vocals else StationType.instrumental)
        return Track(id=re.sub(r"\W+", "_", Path(s.file).name), title=s.title, path=s.path, analysis=self.library.analysis[s.file], state=played_as,
                     played_as=played_as, source="saved", lyrics=s.lyrics, band=s.band, kept=s.title if s.kept else None, saved_as=s.file)

    # ---- files, events and numbers ----

    def tracks(self) -> dict[str, Track]:
        """Every song a player could still ask for."""
        out = [self.now.track if self.now else None, self.coming["track"] if self.coming else None, *self.queue, *self.shelf, *self.played]
        out += [t.other for t in out if t and t.other]
        return {t.id: t for t in out if t}

    def joins(self) -> list[Join]:
        waiting = [self.coming["glide"]] if self.coming else []
        task = self._prepared.task if self._prepared else None
        if task and task.done() and not task.cancelled() and not task.exception():
            waiting.append(task.result())
        return [j for j in [self.now.glide if self.now else None, *waiting] if j]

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
            # Anything younger than this may still be on its way in
            if path not in wanted and time.time() - path.stat().st_mtime > 60:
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
        for q in list(self._listeners):
            if q.full():
                self._listeners.discard(q)  # a player that stopped reading: it will reconnect
            else:
                q.put_nowait(event)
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

    def snapshot(self) -> dict:
        """Everything a player needs to join in."""
        return {"kind": "snapshot", "time": self.clock.wall(self.clock.now()), "state": self.state.model_dump(mode="json"),
                "now": {"track": self.now.track.public(), "began": self._wall(self.now.began), "in_at": self.now.in_at, "cue": self.now.cue, "fade_s": self.now.fade_s,
                        "glide": self.now.glide.public() if self.now.glide else None},
                "transition": self.transition, "paused": self.paused, "hello": self.hello, "hosts": [{"name": h.name, "style": h.style} for h in self.rjs],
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


def _new_join(audio, folder: Path) -> Join:
    path = folder / f"join_{uuid.uuid4().hex}.flac"
    sf.write(path, audio.clip(-1, 1), RATE)
    return Join(path.stem, path, len(audio) / RATE)


def _band(track: Track):
    """The song without its singer, in up to three parts. None if that isn't known."""
    if track.band and track.band.exists():
        return _read(track.band)
    return None if track.played_as.has_vocals else _read(track.path)


def render_blend(old: Track, new: Track, change: Transition, folder: Path) -> Join | None:
    """Runs in a thread."""
    band_a, band_b = _band(old), _band(new)
    if band_a is None or band_b is None:
        return None
    return _new_join(glide.render(_read(old.path), band_a, old.analysis, _read(new.path), band_b, new.analysis, change), folder)


def render_bed(old: Track, change: Transition, seconds: float, folder: Path) -> Join:
    """Runs in a thread."""
    return _new_join(glide.bed(_read(old.path), _band(old), old.analysis, change.out_at, seconds), folder)


def finish(song: GeneratedSong, state: StationState, asked: StationState, words: Lyrics, made_in: float) -> Track:
    """Clean up a new song and measure it. Runs in a thread."""
    strength = 1.0 if asked.genre in HARSH_GENRES else 0.3
    audio = soften(_read(song.path), strength)
    a = analyse(audio, asked.bpm, asked.has_vocals, [LyricLine(**x) for x in song.lyric_lines], song.vocal_db, song.true_vocal_spans)
    sf.write(song.path, audio.clip(-1, 1), RATE)
    if song.band:
        sf.write(song.band, soften(_read(song.band), strength).clip(-1, 1), RATE)
    return Track(id=song.path.stem, title=words.title, path=song.path, analysis=a, state=state, played_as=asked, lyrics=words.text,
                 made_in_s=made_in, band=song.band)
