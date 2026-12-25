"""Turns a listener's message into a StatePatch without any AI.

Used when there is no Gemini key, or when Gemini is slow, rate limited or down.
It reads known words and the cue before them ("no", "more", "less"). When it
finds a contradiction or nothing it knows, it says so instead of guessing.
"""

import re

from .genres import ALWAYS_AROUND, GENRES, INSTRUMENTS, MOODS
from .models import Interpretation, StatePatch, StationState, StationType, normalise_key

NEGATIVE = r"no|not|without|remove|drop|lose|kill|ditch|cut|stop|skip|get rid of|take out|turn off|hate|don'?t want|don'?t like|enough"
LESS = r"less|fewer|quieter|reduce|tone down|turn down|too much|too many|not so much|not too"
POSITIVE = r"more|add|bring|want|with|give me|louder|play|use|include|some|love|like|only|just"
CUE = re.compile(rf"\b(?:(?P<less>{LESS})|(?P<neg>{NEGATIVE})|(?P<pos>{POSITIVE}))\b")
SLOWER = r"slower|slow(?: it| things| this)? down|slow it|too fast|less fast|not so fast|not too fast"
FASTER = r"faster|quicker|speed(?: it| things| this)? up|pick up the pace|too slow|not so slow"


def _vocabulary(table):
    pairs = [(alias, name) for name, row in table.items() for alias in [name, *(row[0] if isinstance(row, tuple) else row)]]
    pairs.sort(key=lambda p: -len(p[0]))  # longest first, so "synth bass" beats "synth"
    lookup = dict(pairs)
    return re.compile(r"(?<![\w-])(" + "|".join(re.escape(a) for a, _ in pairs) + r")(?![\w-])"), lookup


GENRE_RE, GENRE_NAMES = _vocabulary(GENRES)
INSTRUMENT_RE, INSTRUMENT_NAMES = _vocabulary(INSTRUMENTS)
MOOD_RE, MOOD_NAMES = _vocabulary(MOODS)
WORD_LIST = re.compile(r"^[\s,]*(?:(?:the|any|a|an|and|or|nor|&)[\s,]*)*$")

LIST_GOES_ON = re.compile(r"(?:\s*,\s*[\w-]+(?: [\w-]+)?)*\s*,?\s*(?:or|nor)\b")


def _cue(clause: str, start: int, end: int, previous: tuple[int, str] | None) -> str:
    """'neg', 'less' or 'pos' for the word at `start`, from the closest cue before it.

    "no drums or bass" bans both. "no drums, piano" bans only the drums: a bare
    comma ends the "no", because people usually switch to what they do want.
    "no drums, bass or guitar" bans all three: the "or" shows it is one list.
    """
    cues = list(CUE.finditer(clause, 0, start))
    if not cues:
        return "pos"
    last = cues[-1]
    kind = last.lastgroup
    if kind == "pos" and len(cues) > 1 and cues[-2].lastgroup == "neg" and clause[cues[-2].end():last.start()].strip() == "":
        kind = "neg"  # "no more drums", "don't want any more..."
    if kind != "pos" and previous and previous[0] > last.end():
        between = clause[previous[0]:start]
        joined = re.search(r"\b(and|or|nor)\b|&", between) or LIST_GOES_ON.match(clause, end)
        if not (WORD_LIST.match(between) and joined):
            return "pos"
    return kind


def _find(pattern, names, clause):
    """Yield (name, cue) and return the clause with those words blanked out."""
    found, previous = [], None
    for m in pattern.finditer(clause):
        cue = _cue(clause, m.start(), m.end(), previous)
        found.append((names[m[1]], cue))
        previous = (m.end(), cue)
    return found, pattern.sub(lambda m: " " * len(m[0]), clause)


COMEDY = {"unhinged", "deranged", "bonkers", "comedy", "funny", "joke song", "joke songs"}


def _amount(clause):
    if re.search(r"\b(bit|little|slightly|touch|tad)\b", clause):
        return 1.07
    if re.search(r"\b(much|way|lot|really|super)\b", clause):
        return 1.3
    return 1.15


ACTIONS = {
    "undo": r"(undo|go back|put it back|change it back|never ?mind)( that| it| the last (one|change))?",
    "more_like_this": r"((play |give me |do )?more (like this|of this|songs like this)( one)?|(i )?(love|like) this( one| song)?)",
    "keep_vibe": r"(keep|hold|stay (on|with)) (this|the) (vibe|sound|mood)|(keep it|stay) like this|don'?t change (a thing|anything)",
    "skip": r"(skip|next)( this| it)?( song| one| track)?( please)?",
}


def find_action(text: str) -> str | None:
    """Whole-message commands only, so "more like this but faster" is still read as a change."""
    clean = re.sub(r"[.!,]|\bplease\b", "", text.replace("’", "'").lower()).strip()
    return next((name for name, pattern in ACTIONS.items() if re.fullmatch(pattern, clean)), None)


def parse(text: str, state: StationState) -> Interpretation:
    if action := find_action(text):
        return Interpretation(patch=StatePatch(), action=action)
    raw = " " + re.sub(r"\s+", " ", text.replace("’", "'")).strip() + " "
    p, notes = StatePatch(), []
    vocals_on = vocals_off = unhinged = serious = False

    # Topics first, so words inside a topic aren't read as instructions
    def take_topic(m):
        topic = re.sub(r"\s+(please|thanks|pls)$", "", m["topic"].strip(" '\"")).strip()
        if topic:
            p.add_topics.append(topic[:80])
        return " "

    raw = re.sub(r"(?i)\b(?:(?:make |play |write |sing |do |give )*(?:me |us )?(?:a |an |some |the )?(?:next )?"
                 r"(?:songs?|something|one|lyrics|tunes?|tracks?)|sing|rap) about (?P<topic>.+?)(?=[.;!?]| but |, | $)", take_topic, raw)

    m = re.search(r"\b(?:in|to|key of|key:?)\s+(?:the key of )?([A-Ga-g])\s?(#|b|sharp|flat)?\s*(major|minor|maj|min)\b", raw) \
        or re.search(r"\b([A-G])(#|b| sharp| flat)?\s*(major|minor|maj|min)\b", raw) \
        or re.search(r"\bkey of ([A-G])(#|b| sharp| flat)?()\b", raw)
    if m:
        p.key = normalise_key(f"{m[1]}{(m[2] or '').strip()} {m[3] or 'major'}")
        raw = raw.replace(m[0], " ")
    low = raw.lower()

    if not p.key and (m := re.search(r"\b(major|minor) key\b|\bmake it (major|minor)\b", low)):
        p.key = f"{state.key.split()[0]} {m[1] or m[2]}"

    if re.search(r"\b(clean mode off|turn off clean mode|uncensored|explicit)\b", low):
        p.clean_mode = False
    elif re.search(r"\b(clean mode|keep it clean|clean (version|lyrics|songs)|family[ -]friendly|sfw|radio edit|no (swearing|cursing|profanity|swear words))\b", low):
        p.clean_mode = True

    m = re.search(r"\b(\d{2,3})\s*(?:bpm|beats per minute)\b", low)
    if m:
        p.bpm = int(m[1])
        low = low.replace(m[0], " ")
    slower, faster = re.search(rf"\b({SLOWER})\b", low), re.search(rf"\b({FASTER})\b", low)
    if slower and faster:
        notes.append("You asked for both faster and slower, so I left the tempo alone.")
    elif (slower or faster) and not p.bpm:
        factor = _amount(low)
        p.tempo_factor = round(factor if faster else 1 / factor, 3)
    low = re.sub(rf"\b({SLOWER}|{FASTER})\b", " ", low)

    genres, added, banned, lessened, moods, unmoods = [], [], [], [], [], []
    for clause in re.split(r"[.;!?]|\bbut\b|\bthen\b|\binstead\b", low):
        if re.search(r"\bbeatless\b", clause):
            banned.append("drums")
        for m in re.finditer(r"\b(vocals?|singing|singer|lyrics|voices?|sing|instrumentals?|unhinged|deranged|bonkers|comedy|funny|joke songs?|serious|normal)\b", clause):
            off = _cue(clause, m.start(), m.end(), None) in ("neg", "less")
            word = m[1]
            if word.startswith("instrumental"):
                vocals_on, vocals_off = vocals_on or off, vocals_off or not off
            elif word in ("serious", "normal"):
                serious = serious or not off
            elif word in COMEDY:
                unhinged, serious = unhinged or not off, serious or off
            else:
                vocals_on, vocals_off = vocals_on or not off, vocals_off or off
        found, clause = _find(GENRE_RE, GENRE_NAMES, clause)
        for name, cue in found:
            if cue == "pos":
                genres.append(name)
            else:
                banned.append(name)
        found, clause = _find(INSTRUMENT_RE, INSTRUMENT_NAMES, clause)
        for name, cue in found:
            {"pos": added, "neg": banned, "less": lessened}[cue].append(name)
        found, clause = _find(MOOD_RE, MOOD_NAMES, clause)
        for name, cue in found:
            (moods if cue == "pos" else unmoods).append(name)

    for name in sorted(set(added) & (set(banned) | set(lessened))):
        notes.append(f"You asked for {name} and for less or none of it, so I left that as it was.")
        added, banned, lessened = ([x for x in xs if x != name] for xs in (added, banned, lessened))

    if ALWAYS_AROUND & set(banned):
        notes.append("I'll go easier on the drums, but the band always keeps some kind of beat.")
        lessened += [x for x in banned if x in ALWAYS_AROUND]
        banned = [x for x in banned if x not in ALWAYS_AROUND]
    if len(set(genres)) > 1:
        notes.append(f"I can only follow one genre at a time, so I went with {genres[-1]}.")
    if genres:
        p.genre = genres[-1]
    current = p.genre or state.genre
    if current in banned:
        notes.append(f"You ruled out {current}, which is what's playing. Tell me what to switch to.")

    dedupe = lambda xs: list(dict.fromkeys(xs))  # noqa: E731
    p.add_instruments, p.exclude, p.remove_instruments = dedupe(added), dedupe(banned), dedupe(lessened)
    p.add_moods, p.remove_moods = dedupe(moods), dedupe(m for m in unmoods if m not in moods)

    if unhinged:
        p.station_type = StationType.unhinged
    elif vocals_on and vocals_off:
        notes.append("You asked for singing and for no singing, so I left that as it was.")
    elif vocals_off:
        p.station_type = StationType.instrumental
    elif (vocals_on or p.add_topics) and state.station_type is StationType.instrumental:
        p.station_type = StationType.vocal
    elif serious and state.station_type is StationType.unhinged:
        p.station_type = StationType.vocal

    result = Interpretation(patch=p, notes=notes)
    if not result.understood and not notes:
        result.notes = ["I wasn't sure what to change. Try a genre, a tempo, a mood or an instrument."]
    return result
