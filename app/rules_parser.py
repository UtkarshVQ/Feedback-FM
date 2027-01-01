"""Turns a listener's message into a StatePatch without any AI.

Used when there is no Gemini key, or when Gemini is slow, rate limited or down.
It reads known words and the cue before them ("no", "more", "less"). When it
finds a contradiction or nothing it knows, it says so instead of guessing.
"""

import re

from . import languages
from .artists import find_artist
from .genres import ALWAYS_AROUND, FOR_YOU, GENRES, INSTRUMENTS, MOODS, OPPOSITES
from .models import Context, Interpretation, StatePatch, StationState, StationType, normalise_key
from .safety import problem
from .titles import match_title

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


def learn_words() -> None:
    """After the listener has added a genre or an instrument."""
    global GENRE_RE, GENRE_NAMES, INSTRUMENT_RE, INSTRUMENT_NAMES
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


SLOW_BPM, FAST_BPM = 85, 130  # what "keep it slow" and "something fast" aim for
_REST = r"( the| this| that)?( music| songs?| radio| track| it| station)?"
_WHILE = r"( for)?( a| one)?( second| sec| minute| moment| bit| while)?"
ACTIONS = {
    "pause": rf"(can you |could you )?(pause|stop|hold on|hold it|hang on|wait|shut up|mute|stop playing){_REST}{_WHILE}",
    "resume": rf"(ok(ay)? )?(play|resume|unpause|unmute|continue|carry on|go on|go ahead|start|start again|keep going|i'?m back|press play|hit play|back on){_REST}( again)?",
    "save": r"(save|bookmark|favou?rite|remember|keep) (this|that|it)( song| one| track| tune)?( for (later|me))?"
            r"|(add|save) (this|it|that|this song) to (my )?(favou?rites|saved( songs)?|likes|library|collection)",
    "undo": r"(undo|go back|put it back|change it back|never ?mind)( that| it| the last (one|change))?( (to )?(how|the way) it was( before)?)?",
    "more_like_this": r"((play |give me |do )?(some )?more (like this|of this|songs like this)( one)?|(i )?(love|like) this( one| song)?|thumbs up)",
    "dislike": r"(i )?(really )?(hate|dislike|don'?t like|can'?t stand) (this|it)( one| song| track)?|(this|it)( one| song)? (is |'s )?(awful|terrible|rubbish)|thumbs down",
    "keep_vibe": r"(keep|hold|stay (on|with)) (this|the) (vibe|sound|mood)|(keep it|stay) like this|don'?t change (a thing|anything)",
    "previous": r"(play |go (back )?to )?(the )?(previous|last) (song|one|track)( again)?( please)?|(play (that|this|it) again|start (it |this )?(again|over)|from the (top|start))( please)?",
    "skip": r"(skip|next)( this| it)?( song| one| track)?( please)?|play (the )?next( song| one| track)?",
}


def find_action(text: str) -> str | None:
    """Whole-message commands only, so "more like this but faster" is still read as a change."""
    clean = re.sub(r"[.!,]|\bplease\b", "", text.replace("’", "'").lower()).strip()
    return next((name for name, pattern in ACTIONS.items() if re.fullmatch(pattern, clean)), None)


NUMBERED = {"next": 0, "first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}
PLAY = re.compile(r"(?i)^(?:(?:can|could|would) you |please |now )*(?:play|put on|queue(?: up)?|i want to hear|i wanna hear|let'?s hear|go back to)"
                  r"(?: me| us)?(?: the (?:song|track)| that song)?(?: called)? (?P<song>.+?)(?: again| next| now| please)*[.!?]*$")
REMOVE = re.compile(r"(?i)^(?:please |can you )*(?:remove|delete|drop|get rid of|take out|take off|skip|cancel|lose) (?:the )?(?P<song>.+?)"
                    r"(?: from (?:the )?(?:queue|list|line-?up))?(?: please)?[.!?]*$")
OWN_STATION = re.compile(r"(?i)^(?:(?:tune|switch|go|change)(?: (?:in|over|back))? to|play|put on|give me)(?: my)?(?: station)?(?: called)? (?P<name>.+?)(?: station| radio)?(?: please)?[.!?]*$")
_RJ = r"(?:the |our )?(?:rjs?|djs?|hosts?|rakim|luna|presenters?)(?: up| off| again| back)?"
RJ_MODE = [("muted", re.compile(rf"(?i)^(?:please )?(?:mute|silence) {_RJ}(?: please)?[.!]*$")),
           ("on", re.compile(rf"(?i)^(?:please )?(?:unmute|bring back|turn on|turn back on) {_RJ}(?: please)?[.!]*$")),
           ("off", re.compile(rf"(?i)^(?:please )?(?:turn off|switch off|remove|get rid of|lose|no|no more) {_RJ}(?: please)?[.!]*$"))]
SINGER = [("duet", r"(?:a )?duets?|a man and a woman(?: singing)?"), ("choir", r"(?:a )?(?:gospel )?choirs?"),
          ("rap", r"(?:a )?rappers?|rap(?:ped)? (?:vocals?|verses?)"),
          ("woman", r"(?:a )?(?:female|woman'?s?|women|girl'?s?|lady) (?:singers?|vocals?|vocalists?|voices?|singing)|sung by a (?:woman|girl)"),
          ("man", r"(?:a )?(?:male|man'?s?|men|guy'?s?|boy'?s?) (?:singers?|vocals?|vocalists?|voices?|singing)|sung by a (?:man|guy)")]
HOST = re.compile(r"(?i)^(?:(?:switch|change|hand (?:it )?over|swap) to|give me|get me|bring (?:on|in|back)|put on|let me (?:talk|speak) to|i want|where'?s|call)"
                  r" (?P<host>rakim|luna|both(?: of (?:you|them))?)(?: on| back| please)*[.!?]*$")
LYRIC_WISH = re.compile(r"(?i)\b(?:(?:make|have|give|i want|i'd like|can|could|with|and|but|try)\b[^.;!?]*?)?\b(?:the )?(?:lyrics|rhym\w+|wordplay|verses|storytelling)\b[^.;!?]*")
LYRIC_WORDS = re.compile(r"(?i)\b(rhym\w+|wordplay|complex\w*|clever\w*|simpl\w+|deeper|deep|poetic|witt\w+|smart\w*|intricate|better|storytelling|stories|story|funnier|"
                         r"metaphors?|less cheesy|not cheesy|honest|personal|weird\w*|longer|shorter|fewer words|repetitive|catch\w+)\b")


def _find_song(text: str, context: Context) -> Interpretation | None:
    """Requests about songs by name: "play leftovers", "remove the second one"."""
    if m := HOST.match(text):
        return Interpretation(patch=StatePatch(), action="host", target=m["host"].lower().split()[0])
    if mode := next((mode for mode, pattern in RJ_MODE if pattern.match(text)), None):
        return Interpretation(patch=StatePatch(), action="rj", target=mode)
    if m := OWN_STATION.match(text):
        if name := next((s for s in context.stations if s.lower() == m["name"].lower()), None):
            return Interpretation(patch=StatePatch(), action="station", target=name)
    if m := REMOVE.match(text):
        which = re.fullmatch(r"(?i)(next|first|second|third|fourth|fifth|last)(?: song| one| track)?(?: in the queue| up)?", m["song"])
        if which:
            i = NUMBERED[which[1].lower()]
            if -1 <= i < len(context.queue) and context.queue:
                return Interpretation(patch=StatePatch(), action="remove", target=context.queue[i])
            return Interpretation(patch=StatePatch(), notes=["There's no such song waiting."])
        if title := match_title(m["song"], context.queue):
            return Interpretation(patch=StatePatch(), action="remove", target=title)
    if m := PLAY.match(text):
        if title := match_title(m["song"], context.songs):
            return Interpretation(patch=StatePatch(), action="play", target=title)
    return None


def _lyric_wish(text: str) -> tuple[str, str | None]:
    """Take a wish about the writing out of the message: "the lyrics should rhyme more"."""
    parts = re.split(r"(?i)\s*\bbut\b\s*", text)  # "more of this but the lyrics should..." is two wishes
    for i, part in enumerate(parts):
        m = LYRIC_WISH.search(part)
        if m and LYRIC_WORDS.search(m[0]) and not re.search(r"(?i)\b(no|without|remove|stop|clean) (lyrics|rhym)", m[0]):
            wish = re.sub(r"(?i)^(?:and|with|make|have|i want|i'd like|give me|try)\s+", "", m[0].strip(" ,"))
            wish = re.sub(r"(?i)^the lyrics (?:should|could|need to|must|to)\s+(?:be |have )?", "", wish)
            parts[i] = part[: m.start()] + " " + part[m.end():]
            return " but ".join(p.strip() for p in parts if p.strip(" .,!")), wish[:80]
    return text, None


FOR_ME = re.compile(r"(?i)^(?:just |please )*(?:surprise me|(?:play|put on|give me) (?:anything|whatever|something i(?:'d| would| might)? like|whatever i like|a bit of everything|a mix)(?: you (?:like|want))?|my mix|for you)(?: please)?[.!]*$")


def parse(text: str, state: StationState, context: Context | None = None) -> Interpretation:
    if FOR_ME.match(text.replace("’", "'").strip()):
        return Interpretation(patch=StatePatch(genre=FOR_YOU))
    if action := find_action(text):
        return Interpretation(patch=StatePatch(), action=action)
    tidy = re.sub(r"\s+", " ", text.replace("’", "'")).strip()
    if found := _find_song(tidy, context or Context()):
        return found
    if refusal := problem(text, state.clean_mode):
        return Interpretation(patch=StatePatch(), notes=[refusal])
    language = languages.asked_for(tidy, state.language)
    if language is not None:
        tidy = languages.without(tidy)
    text, wish = _lyric_wish(tidy)
    result = _parse_sound(text, state) if text.strip(" .,!?") or not wish and language is None else Interpretation(patch=StatePatch())
    if language is not None:
        result.patch.language = language
        result.notes = [n for n in result.notes if n != UNSURE]
    if wish:
        result.patch.add_lyric_style = [wish]
        result.notes = [n for n in result.notes if n != UNSURE] + ["I'll pass that on to the songwriter. It needs Gemini switched on: my saved songs are already written."]
        if (action := find_action(text)) in ("more_like_this", "keep_vibe"):
            result.action = action
    return result


UNSURE = "I wasn't sure what to change. Try a genre, a tempo, a mood or an instrument."


def _parse_sound(text: str, state: StationState) -> Interpretation:
    raw = " " + re.sub(r"\s+", " ", text.replace("’", "'")).strip() + " "
    p, notes = StatePatch(), []
    vocals_on = vocals_off = unhinged = serious = False

    # Topics first, so words inside a topic aren't read as instructions
    def take_topic(m):
        topic = re.sub(r"\s+(please|thanks|pls)$", "", m["topic"].strip(" '\"")).strip()
        if topic:
            p.add_topics.append(topic[:80])
        return " singing " if m[0].lower().startswith("singing") else " "  # "a woman singing about" also says who sings

    raw = re.sub(r"(?i)^.*\b(?:no,? wait|scratch that|on second thought|actually,? no|i mean)\b[ ,.:]*(?=\w)", " ", raw)  # the last thing said wins

    def drop_topic(m):
        old = next((t for t in state.topics if m["topic"].lower() in t.lower() or t.lower() in m["topic"].lower()), None)
        if old is None:
            return m[0]
        p.remove_topics.append(old)
        return " "

    raw = re.sub(r"(?i)\b(?:forget|drop|enough|no more|stop|not)(?: (?:songs|singing|the ones))?(?: about)? (?:the |my )?(?P<topic>[\w' ]+?)(?=[.;!?,]| but | and | $)", drop_topic, raw)
    raw = re.sub(r"(?i)\b(?:(?:make |play |write |sing |do |give )*(?:me |us )?(?:a |an |some |the )?(?:next )?"
                 r"(?:songs?|something|one|lyrics|tunes?|tracks?)|sing(?:ing)?|rap(?:ping)?) about (?P<topic>.+?)(?=[.;!?]| but |, | $)", take_topic, raw)

    raw = re.sub(r"\s+", " ", raw)
    if artist := find_artist(raw):  # "daft punk vibes" is not punk
        used, p.genre, p.sound = artist
        raw = raw.replace(used, " ")
        notes.append(f"I don't copy real artists, but I know the kind of sound you mean: {p.genre}, {p.sound}.")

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

    m = re.search(r"\b(\d{2,3})\s*(?:bpm|beats (?:per|a) minute)\b", low) \
        or re.search(r"\b(?:tempo|bpm|speed)\b[a-z ,:']{0,25}?\b(\d{2,3})\b", low) \
        or re.search(r"\b(?:keep it|make it|at|to|around|about) (\d{2,3})\b(?!s)", low)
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

    if not (slower or faster or p.bpm) and (m := re.search(r"\b(slow|fast)\b(?! jam)", low)):
        slow, wanted_genre = m[1] == "slow", p.genre or next((GENRE_NAMES[g[1]] for g in GENRE_RE.finditer(low)), None)
        if _cue(low, m.start(), m.end(), None) in ("neg", "less"):
            slow = not slow
        now = GENRES[wanted_genre].bpm if wanted_genre and wanted_genre != state.genre else state.bpm
        p.bpm = min(now, SLOW_BPM) if slow else max(now, FAST_BPM)
        if p.bpm == now:
            notes.append(f"It's already {'slow' if slow else 'fast'}, at {now} BPM. Say {'slower' if slow else 'faster'} if you want more.")
            p.bpm = None if not wanted_genre else p.bpm

    def wanted(m) -> bool:
        """Only a "no" in the same part of the sentence counts."""
        start = max((x.end() for x in re.finditer(r",|\band\b|\bbut\b|[.;!?]", low[:m.start()])), default=0)
        return _cue(low[start:], m.start() - start, m.end() - start, None) == "pos"

    for who, words in SINGER:
        if (m := re.search(rf"\b(?:{words})\b", low)) and wanted(m):
            p.singer, vocals_on, low = who, True, low.replace(m[0], " ")
            break
    names = "|".join(sorted(map(re.escape, INSTRUMENT_NAMES), key=len, reverse=True))
    if (m := re.search(rf"\b(?:lead|solo) ({names})\b|\b({names}) (?:up front|in front|out front|solos?|as the lead|on lead|leading|front and cent(?:er|re))\b", low)) and wanted(m):
        p.lead = INSTRUMENT_NAMES[m[1] or m[2]]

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
        if artist and p.genre != artist[1]:
            p.sound = None
    current = p.genre or state.genre
    if current in banned:
        notes.append(f"You ruled out {current}, which is what's playing. Tell me what to switch to.")

    if both := set(genres) & set(banned):
        name = sorted(both)[0]
        notes.append(f"You asked for {name} and for no {name}. Which is it?")
        genres, banned, p.genre = [x for x in genres if x != name], [x for x in banned if x != name], None
    if m := re.search(r"\b(?:shout|scream|growl|yell)(?:ing|s)?\b", low):
        if _cue(low, m.start(), m.end(), None) in ("neg", "less"):
            banned.append("shouting")
    if clash := next(((a, b) for a in moods for b in moods if b in OPPOSITES.get(a, [])), None):
        notes.append(f"You asked for both {clash[0]} and {clash[1]}. Which should win?")
        moods = [m for m in moods if m not in clash]

    dedupe = lambda xs: list(dict.fromkeys(xs))  # noqa: E731
    p.add_instruments, p.exclude, p.remove_instruments = dedupe(added), dedupe(banned), dedupe(lessened)
    p.add_moods, p.remove_moods = dedupe(moods), dedupe(m for m in unmoods if m not in moods)

    if p.lead in {*banned, *lessened}:
        p.lead = None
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
        result.notes = [UNSURE]
    return result
