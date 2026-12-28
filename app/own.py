"""Genres and instruments the listener adds to the mixer, kept in data/own.json.

Only those the music model was trained on can be added: assets/styles.json, made by scripts/build_styles.py. A new genre needs a
tempo, a band and a sound. The AI describes those once; without it, it borrows them from the nearest genre we have.
"""

import asyncio
import json
import logging
import re
from pathlib import Path

from . import rules_parser
from .artists import without_artists
from .genres import ADDED, GENRES, INSTRUMENT_GROUPS, INSTRUMENTS, MOODS, NEAREST, PUT_AWAY, Genre
from .models import MAX_BPM, MIN_BPM, normalise_key
from .providers.base import ProviderError
from .safety import problem

_KNOWN = json.loads((Path(__file__).resolve().parent.parent / "assets" / "styles.json").read_text(encoding="utf-8"))
STYLES: dict[str, str] = _KNOWN["genres"]  # best known first, each with the nearest of ours
INSTRUMENTS_WE_CAN_ADD: list[str] = _KNOWN["instruments"]
log = logging.getLogger(__name__)


def plain(text: str) -> str:
    return re.sub(r"[^\w&]", "", text.lower())


def borrowed(name: str) -> Genre:
    """Played like the nearest genre we have, under its own name. The name is what the music model listens to most."""
    near = GENRES[STYLES[name]]
    return near._replace(names=[], sound=f"{name}, {near.sound}")


def described(name: str, out: dict) -> Genre:
    """The AI's description, with anything unusable replaced by what the nearest genre has."""
    base, instruments = borrowed(name), {*INSTRUMENTS, *INSTRUMENTS_WE_CAN_ADD}

    def said(value, longest: int) -> str:
        text = without_artists(" ".join(str(value or "").split())).rstrip(". ")
        return "" if problem(text, clean=True) else text[:longest].rsplit(",", 1)[0] if len(text) > longest else text

    try:
        key = normalise_key(str(out.get("key")))
    except ValueError:
        key = base.key
    bpm = out.get("bpm")
    band = {str(x.get("instrument", "")).strip().lower(): said(x.get("how"), 50) for x in out.get("band") or [] if isinstance(x, dict)}
    band = dict([(i, how) for i, how in band.items() if i in instruments][:5])
    sound = said(out.get("sound"), 140)
    return Genre([], bpm if isinstance(bpm, int) and MIN_BPM <= bpm <= MAX_BPM else base.bpm, key,
                 [m for m in dict.fromkeys(str(m).strip().lower() for m in out.get("moods") or []) if m in MOODS][:2] or base.moods,
                 list(band) if len(band) > 1 else base.instruments, base.sound if not sound else sound if plain(name) in plain(sound) else f"{name}, {sound}",
                 said(out.get("voice"), 90) or base.voice, {i: how for i, how in band.items() if how} if len(band) > 1 else base.detail)


class Own:
    def __init__(self, path: Path):
        self.path, self.genres, self.instruments, self.hidden = path, {}, [], []
        self._lock = asyncio.Lock()
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
            self.genres = {n: Genre(**g) for n, g in kept["genres"].items() if n in STYLES}
            self.instruments = [i for i in kept["instruments"] if i in INSTRUMENTS_WE_CAN_ADD]
            self.hidden = [x for x in kept["hidden"] if x in self.genres or x in self.instruments]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # none yet, or a damaged file: they can be added again
        for name, genre in self.genres.items():
            self._learn_genre(name, genre)
        for name in self.instruments:
            self._learn_instrument(name)
        PUT_AWAY.update(self.hidden)
        if self.genres or self.instruments:
            rules_parser.learn_words()

    @staticmethod
    def _learn_genre(name: str, genre: Genre) -> None:
        GENRES[name], NEAREST[name] = genre, STYLES[name]

    @staticmethod
    def _learn_instrument(name: str) -> None:
        INSTRUMENTS.setdefault(name, [])
        group = INSTRUMENT_GROUPS.setdefault(ADDED, [])
        if name not in group:
            group.append(name)

    def shown(self) -> dict[str, list[str]]:
        return {"genres": [g for g in self.genres if g not in self.hidden], "instruments": [i for i in self.instruments if i not in self.hidden]}

    async def add(self, kind: str, name: str, language) -> str | None:
        """Its name on the mixer, or None if the music model doesn't know it."""
        offered = STYLES if kind == "genres" else INSTRUMENTS_WE_CAN_ADD
        name = next((x for x in offered if plain(x) == plain(name)), None)
        if name is None:
            return None
        async with self._lock:
            if name in self.hidden:
                self.hidden.remove(name)
                PUT_AWAY.discard(name)
            elif kind == "genres" and name not in self.genres:
                self.genres[name] = await self._describe(name, language)
                self._learn_genre(name, self.genres[name])
            elif kind == "instruments" and name not in self.instruments:
                self.instruments.append(name)
                self._learn_instrument(name)
            rules_parser.learn_words()
            self._write()
        return name

    @staticmethod
    async def _describe(name: str, language) -> Genre:
        ask = getattr(language, "describe_genre", None)
        try:
            return described(name, await ask(name, STYLES[name], list(MOODS), [*INSTRUMENTS, *INSTRUMENTS_WE_CAN_ADD])) if ask else borrowed(name)
        except ProviderError as e:
            log.warning("%s is played like %s: %s", name, STYLES[name], e)
            return borrowed(name)

    def put_away(self, kind: str, name: str) -> bool:
        """Off the mixer. It stays known, because saved songs and stations may still use it."""
        if name not in self.shown()[kind]:
            return False
        self.hidden.append(name)
        PUT_AWAY.add(name)
        self._write()
        return True

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps({"genres": {n: g._asdict() for n, g in self.genres.items()}, "instruments": self.instruments, "hidden": self.hidden}, ensure_ascii=False, indent=1), encoding="utf-8")
        new.replace(self.path)
