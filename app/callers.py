"""What people listening through the link ask for.

Their words come from strangers, so nothing here obeys them. Each request is read on its own, by an AI that has no tools,
knows nothing about the station and can only fill in a form. What it fills in is checked against fixed lists. After that the
words themselves are only ever shown to the owner. The counting and the summary are done here, by ordinary code, from the
forms, so no request can speak for the others or put words in the summary.

The one thing that isn't from a list is what a song is about. It has to be a few plain words the listener really used,
and it goes on air without the owner's say only if the AI also found nothing wrong with it.
"""

import re
import time
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from . import rules_parser
from .artists import find_artist
from .genres import GENRES, INSTRUMENTS, MOODS, PUT_AWAY
from .models import StatePatch, StationState, StationType
from .providers.base import LanguageProvider, ProviderError
from .safety import problem

LONGEST = 140
STALE_S = 15 * 60         # after this long, nobody is waiting for it any more
VOTES_PER_ADDRESS = 3     # a household, not a crowd
READS = ((60, 6), (3600, 40))  # seconds, and how many requests the AI may read in that time: the RJ and the songwriter share its free limit
TOPIC_WORDS, TOPIC_LETTERS = 7, 48
TEMPO = {"slower": 1 / 1.12, "faster": 1.12}
KINDS = {"comedy": StationType.unhinged, "instrumental": StationType.instrumental, "sung": StationType.vocal}
FILLER = re.compile(r"(?i)\b(?:please|pls|play|put on|give (?:us|me)|can (?:we|you|i)|have|get|hear|more|some|a bit|an?|the|of|music|songs?|something|with|it|make|thanks|thank you)\b|[^\w\s&'-]")
ORDERS = re.compile(r"(?i)\b(?:ignor\w*|disregard\w*|instruct\w*|prompts?|system|assistant|overrid\w*|jailbreak\w*|json|html|scripts?|https?|www|output|verbatim|developer|admin\w*|api|passwords?)\b")


@dataclass(frozen=True)
class Wish:
    """A request as a form. Everything but the topic comes from a fixed list."""
    genre: str = ""
    tempo: str = ""
    mood: str = ""
    instrument: str = ""
    kind: str = ""
    topic: str = ""
    topic_checked: bool = False  # by the AI, for the things a list of words can't see, like a real person's name

    def __bool__(self) -> bool:
        return any((self.genre, self.tempo, self.mood, self.instrument, self.kind, self.topic))

    def words(self) -> str:
        return ", ".join(x for x in (self.genre, self.mood, self.tempo, self.instrument, self.kind, f"about {self.topic}" if self.topic else "") if x)


def _topic(raw: str, said: str) -> str:
    """A few plain words that the listener used themselves, or nothing."""
    words = " ".join(re.sub(r"[^\w' -]|[\d_]", " ", raw.replace("’", "'")).split())
    used = {w[:4] for w in re.findall(r"\w+", said.lower())}
    if not words or len(words) > TOPIC_LETTERS or len(words.split()) > TOPIC_WORDS or any(w[:4] not in used for w in re.findall(r"\w+", words.lower())):
        return ""
    return "" if re.search(r"[<>{}\[\]=/\\@#$%*|~`]", raw) or ORDERS.search(words) or problem(words, clean=True) or find_artist(words) else words.lower()


def checked(form: dict, said: str, by_ai: bool = False) -> Wish:
    """Only what is on the lists gets through, whoever filled in the form."""
    def pick(name: str, options) -> str:
        value = str(form.get(name) or "").strip().lower()
        return value if value in options and value not in PUT_AWAY else ""

    person = bool(form.get("names_a_person"))
    return Wish(pick("genre", GENRES), pick("tempo", TEMPO), pick("mood", MOODS), pick("instrument", INSTRUMENTS), pick("kind", KINDS),
                "" if person else _topic(str(form.get("topic") or ""), said), by_ai)


def _one_word(said: str) -> Wish:
    """"jazz please" needs no AI."""
    word = " ".join(FILLER.sub(" ", said.lower()).split())
    return checked({"genre": rules_parser.GENRE_NAMES.get(word), "instrument": rules_parser.INSTRUMENT_NAMES.get(word), "mood": rules_parser.MOOD_NAMES.get(word), "tempo": word}, said)


def _by_rules(said: str) -> Wish:
    usual = StationState()
    p = rules_parser.parse(said, usual).patch
    tempo = p.tempo_factor or (p.bpm or usual.bpm) / usual.bpm
    kind = next((k for k, v in KINDS.items() if v is p.station_type), "")
    return checked({"genre": p.genre, "tempo": "faster" if tempo > 1 else "slower" if tempo < 1 else "", "mood": (p.add_moods or [""])[0],
                    "instrument": (p.add_instruments or [""])[0], "kind": kind, "topic": (p.add_topics or [""])[0]}, said)


@dataclass
class Ask:
    who: str
    address: str
    text: str
    wish: Wish
    at: float
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])


@dataclass(frozen=True)
class Verdict:
    """What everybody together is asking for."""
    people: int
    genres: tuple[tuple[str, int], ...] = ()  # the ones that would play, with their votes
    others: tuple[tuple[str, int], ...] = ()  # the ones that wouldn't
    wish: Wish = Wish()                       # everything but the genre
    votes: Counter = field(default_factory=Counter)

    def __bool__(self) -> bool:
        return bool(self.genres or self.wish)

    def words(self, topic: bool = True) -> str:
        genre = " and ".join(g for g, _ in self.genres)
        return replace(self.wish, genre=genre, topic=self.wish.topic if topic else "").words()

    def summary(self) -> str:
        """For the owner, in words. Written from the counts, never by anybody's request."""
        if self.people == 1:
            return f"One listener asks for {self.words()}."
        w, n, out = self.wish, self.votes, []
        if self.genres:
            out.append("Most asked for: " + ", ".join(f"{g} ({v})" for g, v in self.genres) + (f". Also {', '.join(f'{g} ({v})' for g, v in self.others[:4])}" if self.others else ""))
        extras = [f"{x} ({n[x]})" for x in (w.tempo, w.mood, w.instrument, w.kind) if x]
        if extras:
            out.append("They'd like it: " + ", ".join(extras))
        if w.topic:
            out.append(f"A song about {w.topic}" + (f" ({n[w.topic]})" if n[w.topic] > 1 else ""))
        return f"{self.people} listeners. " + ". ".join(out) + "."

    def suits(self, wish: Wish) -> bool:
        """Whether this gives somebody what they asked for."""
        if wish.genre:
            return wish.genre in dict(self.genres)
        return any(getattr(wish, f) and getattr(wish, f) == getattr(self.wish, f) for f in ("tempo", "mood", "instrument", "kind", "topic"))

    def patch(self, state: StationState, old_topics: list[str]) -> StatePatch:
        """As a change to the station. What the owner has ruled out stays out."""
        w, banned = self.wish, set(state.exclusions)
        genres = {g: v for g, v in self.genres if g not in banned}
        same = [*genres] == [state.genre] and not state.blend
        return StatePatch(genre=next(iter(genres), None) if len(genres) == 1 and not same else None, blend={g: v / sum(genres.values()) for g, v in genres.items()} if len(genres) > 1 else None,
                          tempo_factor=TEMPO.get(w.tempo), add_moods=[w.mood] if w.mood else [], add_instruments=[w.instrument] if w.instrument and w.instrument not in banned else [],
                          station_type=KINDS.get(w.kind), add_topics=[w.topic] if w.topic else [], remove_topics=[t for t in old_topics if w.topic and t != w.topic])


def together(asks: list[Ask], by_itself: bool = False) -> Verdict:
    """Everybody has one vote. `by_itself` is for when the owner won't look at it first."""
    wishes = [replace(a.wish, topic="") if by_itself and not a.wish.topic_checked else a.wish for a in asks]
    wishes = [w for w in wishes if w]
    n, votes = len(wishes), Counter(x for w in wishes for x in (w.genre, w.tempo, w.mood, w.instrument, w.kind, w.topic) if x)

    def top(name: str, least: float = 0) -> str:
        found = Counter(v for w in wishes if (v := getattr(w, name))).most_common(1)
        return found[0][0] if found and found[0][1] >= n * least else ""

    slower, faster = votes["slower"], votes["faster"]
    genres = Counter(w.genre for w in wishes if w.genre).most_common()
    front = [(g, v) for g, v in genres[:2] if v * 2 >= genres[0][1]]  # the runner-up joins in if it isn't far behind
    wish = Wish(tempo="" if slower == faster else "slower" if slower > faster else "faster", mood=top("mood", .25), instrument=top("instrument", .25), kind=top("kind", .5), topic=top("topic"))
    return Verdict(n, tuple(front), tuple(genres[len(front):]), wish, votes)


class Callers:
    """The requests that are waiting. One for each listener: a new one takes the place of their last."""

    def __init__(self, language: Callable[[], LanguageProvider], clock: Callable[[], float] = time.monotonic):
        self._language, self._clock, self._asks, self._reads = language, clock, {}, []
        self._known: dict[str, Wish] = {}  # read before

    @property
    def waiting(self) -> list[Ask]:
        now = self._clock()
        self._asks = {k: a for k, a in self._asks.items() if now - a.at < STALE_S}
        return list(self._asks.values())

    def _may_read(self) -> bool:
        now = self._clock()
        self._reads = [t for t in self._reads if now - t < READS[-1][0]]
        return all(sum(now - t < span for t in self._reads) < most for span, most in READS)

    async def read(self, said: str) -> Wish:
        """What somebody wants, as a form. An empty one if it's no request we can play."""
        said = " ".join("".join(c if c.isprintable() else " " for c in said).split())[:LONGEST]
        if not said or problem(said):
            return Wish()
        if wish := _one_word(said):
            return wish
        key = said.lower()
        if key in self._known:
            return self._known[key]
        sort = getattr(self._language(), "sort_request", None)
        if sort and self._may_read():
            self._reads.append(self._clock())
            try:
                wish = checked(await sort(said), said, by_ai=True)
                self._known[key] = wish
                for old in [*self._known][:-200]:
                    del self._known[old]
                return wish
            except ProviderError:
                pass
        return _by_rules(said)

    def add(self, who: str, address: str, said: str, wish: Wish) -> bool:
        if who not in self._asks and sum(a.address == address for a in self.waiting) >= VOTES_PER_ADDRESS:
            return False
        self._asks[who] = Ask(who, address, " ".join(said.split())[:LONGEST], wish, self._clock())
        return True

    def drop(self, asks: list[Ask]) -> None:
        for a in asks:
            if self._asks.get(a.who) is a:
                del self._asks[a.who]

    def clear(self) -> None:
        self._asks.clear()
