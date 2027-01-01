"""What web/player.js does in a browser, for Discord: songs that start on time, crossfades, and an RJ who talks over quieter music.

Discord asks for 20 milliseconds of sound at a time, from a thread of its own. Positions are counted in samples: `pos` is the music's,
and it stands still during a pause, while the RJ can go on.
"""

import io
import math
import threading
from collections import deque
from dataclasses import dataclass, field

import numpy as np
import soundfile as sf

RATE, FRAME, LIVE_RATE = 48000, 960, 24000
JOIN_S, DUCKED, THINKING_S = .03, .22, 9
LONGEST_S, LONGEST_LINE_S = 900, 180  # nothing a station sends is longer
HEAD_START_S, CAUGHT_UP_S, GIVE_UP_S = .15, .25, 15  # for a live voice: before it begins, after it ran dry, and when nothing more comes


def resample(sound: np.ndarray, rate: int) -> np.ndarray:
    """All of a sound at once, to Discord's 48kHz."""
    if rate == RATE or not len(sound):
        return sound
    n = round(len(sound) * RATE / rate)
    return np.fft.irfft(np.fft.rfft(sound, axis=0)[:n // 2 + 1], n, axis=0).astype(np.float32) * (n / len(sound))


def decode(data: bytes, longest_s: float = LONGEST_S) -> np.ndarray:
    """A sound file as 48kHz stereo, in 16 bits to save memory."""
    with sf.SoundFile(io.BytesIO(data)) as f:
        if not 8000 <= f.samplerate <= 96000 or not 1 <= f.channels <= 2:
            raise ValueError("not a song")
        sound = f.read(int(longest_s * f.samplerate), dtype="float32", always_2d=True)
    sound = np.nan_to_num(resample(sound, f.samplerate))
    return (np.clip(np.repeat(sound, 2, axis=1) if sound.shape[1] == 1 else sound, -1, 1) * 32767).astype(np.int16)


class Doubler:
    """The live voice comes at 24kHz, in pieces. This doubles the rate without a seam between them."""
    TAPS = np.sinc(np.arange(-47, 48) / 2) * np.hamming(95)

    def __init__(self):
        self.before = np.zeros(len(self.TAPS) - 1)

    def __call__(self, piece: np.ndarray) -> np.ndarray:
        x = np.zeros(len(self.before) + len(piece) * 2)
        x[:len(self.before)] = self.before
        x[len(self.before)::2] = piece
        self.before = x[len(x) - len(self.before):]
        return np.convolve(x, self.TAPS, "valid").astype(np.float32)


@dataclass(eq=False)
class Voice:
    """A song, or the piece between two, that is playing or about to."""
    sound: np.ndarray
    gain: float
    start: int
    offset: int
    fade_in: int
    ends: int | None = None
    fade_out: int = 1
    down_from: float = 1

    @property
    def over(self) -> int:
        end = self.start + len(self.sound) - self.offset
        return end if self.ends is None else min(end, self.ends)

    def _down(self, t):
        if self.ends is None:
            return 1.
        return self.down_from * np.cos(np.clip((t - self.ends + self.fade_out) / self.fade_out, 0, 1) * math.pi / 2)

    def level(self, t):
        return self.gain * np.sin(np.clip((t - self.start) / self.fade_in, 0, 1) * math.pi / 2) * self._down(t)

    def end(self, when: int, fade: int, now: int) -> None:
        """Fade out from `when`. In the middle of another fade, carry on from there."""
        self.down_from = float(self._down(now))
        self.fade_out, self.ends = max(1, fade), max(when, now) + max(1, fade)


@dataclass(eq=False)
class Line:
    """Something the RJ says: all there, or still arriving."""
    id: str
    quick: bool = False  # an "mm-hm", with the answer still to come
    link: bool = False   # part of a talk segment: the music under it is already quiet
    done: bool = False
    needs: int = int(HEAD_START_S * RATE)
    waited: int = 0
    ready: int = 0
    pieces: deque = field(default_factory=deque)

    def add(self, sound: np.ndarray) -> None:
        if self.ready < LONGEST_LINE_S * RATE:
            self.pieces.append(sound)
            self.ready += len(sound)

    def take(self, n: int) -> np.ndarray | None:
        """The next n samples, silence while it waits for more, or None when it's finished."""
        if not self.done and self.ready < max(n, self.needs):
            self.needs = self.needs or int(CAUGHT_UP_S * RATE)
            self.waited += n
            if self.waited > GIVE_UP_S * RATE:
                self.done = True
            return np.zeros(n, np.float32)
        if not self.ready:
            return None
        self.waited, self.needs, out, have = 0, 0, np.zeros(n, np.float32), 0
        while self.pieces and have < n:
            piece = self.pieces.popleft()
            part = piece[:n - have]
            out[have:have + len(part)] = part
            if len(part) < len(piece):
                self.pieces.appendleft(piece[len(part):])
            have += len(part)
        self.ready -= have
        return out


def _towards(now: float, target: float, seconds: float) -> float:
    return target + (now - target) * math.exp(-FRAME / RATE / seconds)


class Mixer:
    def __init__(self, volume: float = .6):
        self.pos, self.volume = 0, volume
        self.paused = False
        self.held = False  # silent in this channel only, while the station goes on
        self.voices: dict[str, Voice | None] = {}  # None: wanted, but still loading
        self._leaving: list[Voice] = []
        self._lines: deque[Line] = deque()
        self._linked: tuple[int, list[Line]] | None = None  # a talk segment, and when it starts
        self._speaking: Line | None = None
        self._thinking = 0
        self._duck = self._up = self._limit = 1.
        self._last_volume = volume
        self.loudest = 0.  # of everything sent so far, for the log
        self._lock = threading.Lock()

    # ---- the music ----

    def at(self, seconds: float) -> int:
        """The position that comes so many seconds from now."""
        return self.pos + round(seconds * RATE)

    def start(self, id_: str, sound: np.ndarray, gain: float, when: int, in_at: float, fade_s: float) -> bool:
        """Play from `in_at` seconds into it. Joins late if it has to."""
        with self._lock:
            offset = max(0, round(in_at * RATE))
            if when < self.pos:
                offset, when, fade_s = offset + self.pos - when, self.pos, .5
            if offset >= len(sound):
                self.voices.pop(id_, None)
                return False
            self.voices[id_] = Voice(sound, gain, when, offset, max(1, round(fade_s * RATE)))
            return True

    def expect(self, id_: str) -> None:
        with self._lock:
            self.voices[id_] = None

    def expects(self, id_: str) -> bool:
        return self.voices.get(id_, 0) is None

    def give_up(self, id_: str) -> None:
        with self._lock:
            if self.expects(id_):
                del self.voices[id_]

    def end(self, id_: str, when: int, fade_s: float) -> None:
        with self._lock:
            if voice := self.voices.get(id_):
                voice.end(when, round(fade_s * RATE), self.pos)

    def leave(self, ids, when: int, fade_s: float) -> None:
        """Fade these out and forget them, so the same song can start again."""
        with self._lock:
            for id_ in list(ids):
                if (voice := self.voices.pop(id_, None)) and voice.start < when:
                    if voice.ends is None or voice.ends > when + round(fade_s * RATE):
                        voice.end(when, round(fade_s * RATE), self.pos)
                    self._leaving.append(voice)

    def keep_only(self, ids) -> None:
        """Stop anything the station isn't playing any more, unless it's on its way out."""
        with self._lock:
            gone = [i for i, v in self.voices.items() if i not in ids and (v is None or v.ends is None)]
        self.leave(gone, self.pos, .5)

    def heard(self, id_: str) -> float | None:
        """How far into a song we are, in seconds."""
        voice = self.voices.get(id_)
        return (voice.offset + self.pos - voice.start) / RATE if voice else None

    # ---- the RJ ----

    def say(self, line: Line) -> None:
        with self._lock:
            self._lines.append(line)

    def talk(self, lines: list[Line], when: int) -> None:
        """A talk segment, for when the band has stepped back."""
        with self._lock:
            self._linked = (when, lines)

    def drop_talk(self) -> None:
        with self._lock:
            self._linked = None
            self._lines = deque(x for x in self._lines if not x.link)
            if self._speaking and self._speaking.link:
                self._speaking = None

    def hush(self) -> None:
        with self._lock:
            self._lines.clear()
            self._speaking = self._linked = None
            self._thinking = 0

    def _voice(self) -> np.ndarray:
        if self._linked and self.pos >= self._linked[0] and not self.paused:
            if not self._speaking and not self._lines:
                self._lines.extend(self._linked[1])
            self._linked = None
        while True:
            if self._speaking is None:
                if not self._lines:
                    return np.zeros(FRAME, np.float32)
                self._speaking, self._thinking = self._lines.popleft(), 0
            if (out := self._speaking.take(FRAME)) is not None:
                return out
            if self._speaking.quick and not self._lines:
                self._thinking = THINKING_S * RATE
            self._speaking = None

    # ---- both ----

    def _music(self) -> np.ndarray:
        out, first, last = np.zeros((FRAME, 2), np.float32), self.pos, self.pos + FRAME
        for voice in [*self.voices.values(), *self._leaving]:
            if voice is None:
                continue
            a, b = max(first, voice.start), min(last, voice.over)
            if a < b:
                skip = voice.offset - voice.start
                t = np.arange(a, b)
                out[a - first:b - first] += voice.sound[a + skip:b + skip] * (voice.level(t)[:, None].astype(np.float32) / 32768)
        self.pos = last
        self._leaving = [v for v in self._leaving if v.over > last]
        for id_ in [i for i, v in self.voices.items() if v and v.over <= last]:
            del self.voices[id_]
        return out

    def render(self) -> bytes:
        """The next 20 milliseconds, as Discord wants them."""
        with self._lock:
            talk = self._voice()
            if self._thinking:
                self._thinking = max(0, self._thinking - FRAME)
            quiet = self._thinking or self._speaking and not self._speaking.link
            duck, up = _towards(self._duck, DUCKED if quiet else 1, .08 if quiet else .35), _towards(self._up, 0 if self.paused else 1, .06)
            ramp = np.linspace(self._duck * self._up, duck * up, FRAME, dtype=np.float32)[:, None]
            music = self._music() * ramp if up > .001 or not self.paused else np.zeros((FRAME, 2), np.float32)
            self._duck, self._up = duck, up
            wanted = 0. if self.held else self.volume
            volume, self._last_volume = np.linspace(self._last_volume, wanted, FRAME, dtype=np.float32)[:, None], wanted
            out = (music + talk[:, None]) * .9 * volume
            top = float(np.abs(out).max())
            limit = min(1, .89 / top) if top > 0 else 1.
            limit = limit if limit < self._limit else _towards(self._limit, limit, .2)
            out *= np.interp(np.arange(FRAME), (0, 96), (self._limit, limit))[:, None]
            self._limit = limit
            self.loudest = max(self.loudest, min(top, 1))
        return (np.clip(out, -1, 1) * 32767).astype("<i2").tobytes()
