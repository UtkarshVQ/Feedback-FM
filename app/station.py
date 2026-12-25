"""The station: keeps songs ready, plays them back to back, and reacts to the listener.

Two loops share one GPU-bound queue:
  _produce  makes the next songs, one at a time, for the newest version of the station
  _play     decides what plays when. It owns the clock; players just follow along

A correction never stops the music. The current song carries on until the first song
with the new sound is ready, then we leave it at the next break in the singing.
"""

import asyncio
import json
import math
import random
import re
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import soundfile as sf

from . import config
from .analysis import LyricLine, SongAnalysis, analyse
from .audio import RATE, soften
from .genres import NOTE_NAMES
from .library import ASSETS, Library
from .lyrics import fit, natural_length
from .models import GeneratedSong, Interpretation, Lyrics, SongRequest, StationState, StationType
from .providers.base import NotReady, ProviderError
from .providers.mock_language import MockLanguage
from .state import apply_patch
from .transitions import Transition, is_big_change, plan

LEAD_S = 4.0            # players get this much notice of the next song, to load it
TICK_S = 0.2
MIN_PLAY_S = 20.0       # a correction never cuts a song shorter than this: a few seconds of a song sounds like a mistake
SHELF = 4               # discarded songs kept in case of an undo
KEEP_PLAYED = 3         # finished songs kept on disk, for players that are a little behind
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

    def public(self) -> dict:
        a = self.analysis
        return {"id": self.id, "title": self.title, "url": f"/audio/{self.id}", "source": self.source, "genre": self.played_as.genre,
                "seconds": a.end, "gain": a.gain, "bpm": a.bpm, "bpm_confidence": a.bpm_confidence, "key": a.key,
                "key_confidence": a.key_confidence, "asked_bpm": self.played_as.bpm, "asked_key": self.played_as.key,
                "vocals": a.vocals, "lines": [x.model_dump() for x in a.lyrics],
                "other": {"id": self.other.id, "url": f"/audio/{self.other.id}"} if self.other else None}


@dataclass
class Playing:
    track: Track
    began: float      # clock time when the song was at in_at
    in_at: float
    speed: float = 1.0

    def position(self, t: float) -> float:
        return self.in_at + max(0.0, t - self.began) * self.speed

    def when(self, position: float) -> float:
        return self.began + (position - self.in_at) / self.speed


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
    return (state.genre, state.bpm, state.key, state.moods, state.instruments, state.exclusions, state.station_type, state.clean_mode)


def content_of(state: StationState) -> tuple:
    return (*sound_of(state), state.topics)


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
                 clock: Clock | None = None, seed: int | None = None, second_versions: bool = True):
        self.providers, self.clock, self.state = providers, clock or Clock(), state or StationState()
        self.folder, self.songs_folder = folder, folder / "songs"
        self.library, self.backup_language = Library(), MockLanguage()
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
        self._played_since_talk = 0

    # ---- starting and stopping ----

    async def start(self) -> None:
        self.songs_folder.mkdir(parents=True, exist_ok=True)
        for old in self.songs_folder.glob("*.flac"):  # left from the last run, nothing points to them any more
            old.unlink(missing_ok=True)
        t = self.clock.now()
        first = self._saved_track()
        self.now = Playing(first, t, first.analysis.start)
        self._count_play(first)
        self._publish("rj", text=await self._rj_line("welcome", []))
        self._tasks = [asyncio.create_task(self._forever(self._play)), asyncio.create_task(self._forever(self._produce))]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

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
        async with self._talking:
            try:
                meaning = await self.providers.language.interpret(text, self.state)
            except ProviderError as e:
                self._failed("language", e)
                meaning = await self.backup_language.interpret(text, self.state)
            changes, notes = self._act_on(meaning)
            event = "change" if changes else "unclear"
            line = await self._rj_line(event, changes or meaning.notes) if meaning.action is None else changes[0]
            ack_s = round(time.perf_counter() - wall, 3)
            if meaning.action is None and changes and self._sound_now() != sound_of(self.state):
                self.corrections.append(Correction(heard_at, text, sound_of(self.state), ack_s))
            reply = {"text": text, "changes": changes, "notes": notes, "rj": line, "ack_s": ack_s, "understood_by": meaning.source,
                     "revision": self.state.revision}
            self._publish("heard", **reply)
            return reply

    def _act_on(self, meaning: Interpretation) -> tuple[list[str], list[str]]:
        if meaning.action == "undo":
            if not self.history:
                return ["There's nothing to undo."], []
            old, back = self.state, self.history.pop()
            self._switch_to(back.model_copy(update={"revision": old.revision + 1}), remember=False)
            return ["Fine, back to how it was."], []
        if meaning.action == "skip":
            self.leave_now = True
            self._wake.set()
            return ["Next one, then."], []
        if meaning.action == "keep_vibe":
            self._hold = math.inf
            return ["Noted. Nobody touches anything."], []
        if meaning.action == "more_like_this":
            liked = self.now.track.played_as
            self._switch_to(liked.model_copy(update={"revision": self.state.revision + 1, "topics": self.state.topics,
                                                     "clean_mode": self.state.clean_mode}))
            self._hold = HOLD_AFTER_LIKE
            self.leave_now = False  # they like this one: let it play
            return [f"More like {self.now.track.title}, then."], []
        new, changes = apply_patch(self.state, meaning.patch)
        if changes:
            self._hold = 0
            self._switch_to(new)
        return changes, meaning.notes

    def _switch_to(self, new: StationState, remember: bool = True) -> None:
        if remember:
            self.history = [*self.history[-19:], self.state]
        self.state = new
        self._changed_at = self.clock.now()
        everything = [*self.queue, *self.shelf]
        self.queue = [t for t in everything if content_of(t.state) == content_of(new)][: config.BUFFER]
        dropped = [t for t in everything if t not in self.queue]
        self.metrics.discarded += sum(t not in self.shelf for t in dropped)
        self.shelf = deque(dropped[:SHELF])
        self.leave_now = self._sound_now() != sound_of(new)
        self._tidy()
        self._wake.set()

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

    async def _rj_line(self, event: str, details: list[str]) -> str:
        seed = self.rng.randrange(10**6)
        try:
            return await self.providers.language.dj_line(event, self.state, details, seed)
        except ProviderError as e:
            self._failed("language", e)
            return await self.backup_language.dj_line(event, self.state, details, seed)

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
            if len(self.queue) >= config.BUFFER:
                second = next((t for t in self.queue if not t.other_tried), None) if self.second_versions else None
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
            urgent = self.leave_now and not self.queue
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
            song.path.unlink(missing_ok=True)
            raise ProviderError(f"could not read the song: {type(e).__name__}: {e}") from e
        self.metrics.songs_made += 1
        self.metrics.cost_usd += song.cost_usd
        self.metrics.making_s = [*self.metrics.making_s[-199:], round(made_in, 1)]
        if reason := problem_with(track, seconds):
            self.metrics.rejected += 1
            track.path.unlink(missing_ok=True)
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
        planned: tuple | None = None
        while True:
            await self.clock.sleep(TICK_S)
            t = self.clock.now()
            self._measure()
            if self.coming:
                if t >= self.coming["at"]:
                    self._change_over()
                continue
            position = self.now.position(t)
            candidate = self.queue[0] if self.queue else None
            if self.leave_now and candidate:
                # Agreed as late as possible, so another correction can still change it
                leave_after = max(position + LEAD_S, self.now.in_at + MIN_PLAY_S)
                change = plan(self.now.track.analysis, candidate.analysis, leave_after=leave_after,
                              big_change=self._big_change_to(candidate))
                if change.out_at - position <= LEAD_S + 1:
                    self._commit(candidate, change)
                continue
            if candidate:
                key = (self.now.track.id, candidate.id)
                if planned is None or planned[0] != key:
                    planned = (key, plan(self.now.track.analysis, candidate.analysis, big_change=self._big_change_to(candidate)))
                if position >= planned[1].out_at - LEAD_S:
                    self._commit(candidate, planned[1])
            else:
                saved = self._saved_track(peek=True)
                change = plan(self.now.track.analysis, saved.analysis, big_change=self._big_change_to(saved))
                if position >= change.out_at - LEAD_S:
                    self._commit(self._saved_track(), change)

    def _big_change_to(self, track: Track) -> bool:
        return is_big_change(self.now.track.played_as, track.played_as)

    def _commit(self, track: Track, change: Transition) -> None:
        """Tell the players what is next. From here it will happen, whatever else changes."""
        at = max(self.clock.now(), self.now.when(change.out_at))
        if track in self.queue:
            self.queue.remove(track)
        self.coming = {"track": track, "change": change, "at": at}
        if sound_of(track.state) == sound_of(self.state) or track.source == "saved":
            self.leave_now = self.leave_now and track.source == "saved"
        begins = at + change.enter_after
        for c in self.corrections:
            if c.audible_s is None and track.source == "new" and c.sound == sound_of(track.state):
                c.audible_s = round(begins - c.at, 1)
                self._publish("correction_audible", text=c.text, seconds=c.audible_s)
        self._publish("next", **self._coming_public())
        self._wake.set()

    def _coming_public(self) -> dict:
        c = self.coming
        return {"track": c["track"].public(), "change": c["change"].model_dump(), "at": self.clock.wall(c["at"])}

    def _change_over(self) -> None:
        c, self.coming = self.coming, None
        self.played.append(self.now.track)
        self.now = Playing(c["track"], c["at"] + c["change"].enter_after, c["change"].in_at, c["change"].speed)
        self._count_play(self.now.track)
        self._publish("now", track=self.now.track.public(), change=c["change"].why)
        self._tidy()

    def _count_play(self, track: Track) -> None:
        self.metrics.songs_played += 1
        self.metrics.saved_played += track.source == "saved"
        self._last_tick = self.clock.now()

    def _measure(self) -> None:
        """Dead air is any moment when the current song has already run out."""
        t = self.clock.now()
        gone, self._last_tick = t - self._last_tick, t
        level = len(self.queue)
        self.metrics.buffer_seconds[level] = self.metrics.buffer_seconds.get(level, 0) + gone
        ended = self.now.when(self.now.track.analysis.end)
        if t > ended:
            self.metrics.dead_air_s += min(gone, t - ended)

    def _saved_track(self, peek: bool = False) -> Track:
        """The closest saved song, for when nothing new is ready."""
        s = self.library.pick_fallback(self.state, list(self._recent_saved))
        if not peek:
            self._recent_saved.append(s.file)
        played_as = StationState(genre=s.genre, bpm=s.bpm, key=s.key, instruments=tuple(s.instruments),
                                 station_type=StationType.unhinged if s.comedy else StationType.vocal if s.vocals else StationType.instrumental)
        return Track(id=re.sub(r"\W+", "_", s.file), title=s.title, path=ASSETS / s.file, analysis=self.library.analysis[s.file],
                     state=played_as, played_as=played_as, source="saved")

    # ---- files, events and numbers ----

    def tracks(self) -> dict[str, Track]:
        """Every song a player could still ask for."""
        out = [self.now.track if self.now else None, self.coming["track"] if self.coming else None, *self.queue, *self.shelf, *self.played]
        out += [t.other for t in out if t and t.other]
        return {t.id: t for t in out if t}

    def _tidy(self) -> None:
        """Delete songs nobody can ask for any more."""
        while len(self.shelf) > SHELF:
            self.shelf.pop()
        wanted = {t.path for t in self.tracks().values()}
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
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._listeners.discard(q)

    def is_listening(self, q: asyncio.Queue) -> bool:
        return q in self._listeners

    def _failed(self, what: str, error: Exception) -> None:
        self.metrics.failures += 1
        self._publish("problem", text=f"{what}: {error}")

    def _publish(self, kind: str, **data) -> None:
        event = {"kind": kind, "time": self.clock.wall(self.clock.now()), **data}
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
                "now": {"track": self.now.track.public(), "began": self.clock.wall(self.now.began), "in_at": self.now.in_at, "speed": self.now.speed},
                "next": self._coming_public() if self.coming else None, "queue": [t.public() for t in self.queue],
                "making": self.making, "music_ready": self.music_ready, "can_undo": bool(self.history), "metrics": self.numbers()}

    def numbers(self) -> dict:
        m, done = self.metrics, [c for c in self.corrections if c.audible_s is not None]

        def mid(values):
            return round(sorted(values)[len(values) // 2], 2) if values else None

        return {"songs_played": m.songs_played, "saved_played": m.saved_played, "songs_made": m.songs_made, "discarded": m.discarded,
                "rejected": m.rejected, "failures": m.failures, "dead_air_s": round(m.dead_air_s, 1), "cost_usd": round(m.cost_usd, 4),
                "making_s": mid(m.making_s), "corrections": len(self.corrections), "rj_reply_s": mid([c.ack_s for c in self.corrections]),
                "change_audible_s": mid([c.audible_s for c in done]), "buffer": len(self.queue),
                "buffer_seconds": {k: round(v) for k, v in sorted(m.buffer_seconds.items())}}


def finish(song: GeneratedSong, state: StationState, asked: StationState, words: Lyrics, made_in: float) -> Track:
    """Clean up a new song and measure it. Runs in a thread."""
    audio, rate = sf.read(song.path, always_2d=True, dtype="float32")
    if rate != RATE:
        raise ValueError(f"expected {RATE}Hz, got {rate}")
    audio = soften(audio, 1.0 if asked.genre in HARSH_GENRES else 0.3)
    a = analyse(audio, asked.bpm, asked.has_vocals, [LyricLine(**x) for x in song.lyric_lines], song.vocal_db, song.true_vocal_spans)
    sf.write(song.path, audio.clip(-1, 1), RATE)
    return Track(id=song.path.stem, title=words.title, path=song.path, analysis=a, state=state, played_as=asked, lyrics=words.text, made_in_s=made_in)
