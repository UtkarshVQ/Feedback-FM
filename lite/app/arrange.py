"""How the band plays one song: which kind of each instrument, what joins in, who sings, the texture.

A station says "synth". Every song picks its own kind, so an hour of one station isn't one sound.
The listener's instruments are a starting point: the band may add something that suits them, unless
it is banned. With Gemini on, the songwriter gets this as a suggestion and fits it to the words.
Likes and dislikes (app/taste.py) weigh every choice.
"""

import random

from . import rules_parser
from .blend import genre_of, led
from .genres import FOR_YOU, GENRES, NOTE_NAMES, OPPOSITES, PUT_AWAY, family
from .models import USUAL_BPM, USUAL_KEY, Arrangement, StationState
from .taste import Taste

EXPLORE = 0.2     # how often a choice ignores what the listener likes, so the radio can still surprise
GUEST = 0.6       # how often an extra instrument joins in
OTHER_VOICE = 0.4
STEPS = [0, 0, 5, 7, 2, 10]  # how far a song's key may be from the station's

SOFT = {"relaxed", "calm", "warm", "dreamy", "sad", "romantic", "smooth", "nostalgic"}
HARD = {"energetic", "aggressive", "dark", "dramatic", "happy", "playful"}

# instrument: kinds that suit a soft song, kinds that suit a hard one. Free text: add your own
KINDS = {
    "synth": (["glassy FM bells", "warm analog polysynth", "slow swelling Juno chords", "soft plucked synth", "wobbly tape synth melody", "glowing Mellotron-like synth"],
              ["bright supersaw stabs", "squelchy acid synth line", "restless arpeggiated synth", "distorted lead synth", "chiptune square-wave hook", "brassy eighties synth", "talking formant synth"]),
    "synth pads": (["hazy evolving pads", "choir-like pads", "warm analog string pads", "breathing glass pads"], ["dark droning pads", "sidechained pumping pads", "gritty wavetable pads"]),
    "synth bass": (["round sine sub bass", "rubbery Moog bass", "soft analog bass"], ["growling reese bass", "distorted 808 bass", "plucky FM bass", "acid bassline", "sliding sub bass"]),
    "bass": (["warm fretless bass", "mellow fingerstyle bass", "dubby deep bass"], ["slap bass", "picked overdriven bass", "bouncy octave bass", "fuzz bass"]),
    "upright bass": (["woody upright bass", "bowed double bass"], ["walking upright bass", "slapped double bass"]),
    "drums": (["brushed drums", "dusty sampled drums", "soft rimshots and shaker", "slow tape-worn drum machine"],
              ["punchy live drums", "tight dry breakbeat", "crisp drum machine and claps", "big tom-heavy drums"]),
    "percussion": (["soft shakers and congas", "hand drums and rim clicks"], ["log drums", "bongos and cowbell", "clattering found-sound percussion", "timbales"]),
    "piano": (["felt upright piano", "sparse jazz piano chords", "wistful grand piano"], ["pounding house piano", "honky-tonk piano", "rolling gospel piano", "percussive prepared piano"]),
    "electric piano": (["mellow Rhodes chords", "tremolo Wurlitzer", "glassy DX7 electric piano"], ["funky wah Clavinet and Rhodes", "overdriven Wurlitzer riffs"]),
    "organ": (["soft church organ", "drowsy Hammond organ"], ["swirling Leslie organ", "stabbing garage organ"]),
    "clavinet": (["muted clavinet"], ["wah clavinet riffs"]),
    "accordion": (["wistful French accordion waltz lines", "breathy concertina"], ["wheezing folk accordion riff", "driving Tejano accordion"]),
    "acoustic guitar": (["fingerpicked nylon guitar", "soft folk strumming", "slide on an old acoustic guitar"], ["fast flamenco guitar", "bright strummed twelve-string", "percussive acoustic riffs"]),
    "electric guitar": (["clean chorus guitar", "tremolo surf guitar", "jazzy hollow-body guitar", "shimmering delay guitar"],
                        ["crunchy riffs", "wah funk guitar", "fuzz guitar lead", "palm-muted guitars", "choppy disco guitar", "twangy baritone guitar"]),
    "pedal steel": (["weeping pedal steel"], ["swooping pedal steel licks"]),
    "banjo": (["slow clawhammer banjo"], ["fast bluegrass banjo rolls"]),
    "strings": (["lush slow violins", "solo cello melody", "chamber string quartet"], ["staccato string stabs", "sweeping disco strings", "dramatic orchestral strings", "scratchy fiddle"]),
    "horns": (["muted soft horns", "warm flugelhorn section"], ["punchy horn stabs", "New Orleans brass riffs", "blaring mariachi horns"]),
    "brass": (["low warm trombones"], ["fanfare brass", "marching band brass"]),
    "saxophone": (["smoky tenor saxophone", "breathy late-night alto sax", "soft soprano sax"], ["raspy honking saxophone riff", "wailing eighties sax solo", "baritone sax riffs"]),
    "trumpet": (["muted jazz trumpet", "lonely flugelhorn"], ["bright mariachi trumpet", "bold trumpet fanfare hook"]),
    "flute": (["airy wooden flute", "breathy jazz flute"], ["fluttering funk flute", "trilling pan flute hook"]),
    "tuba": (["soft tuba bassline"], ["stomping oompah tuba"]),
    "harmonica": (["lonesome harmonica"], ["wailing blues harmonica"]),
    "vocoder": (["soft vocoder harmonies", "whispered talkbox"], ["robotic vocoder hook", "funky talkbox lead"]),
    "timpani": (["distant timpani rolls"], ["thundering timpani"]),
}

# What might join in, by genre. Anything the band doesn't already have
GUESTS = {
    "pop": ["handclaps", "marimba plucks", "muted trumpet", "string stabs", "acoustic guitar strums", "vocal chops"],
    "chill rap": ["jazz flute sample", "upright bass", "muted trumpet", "vibraphone", "nylon guitar loop", "vinyl crackle"],
    "trap": ["music box", "plucked koto", "dark choir", "detuned piano", "flute loop", "orchestral hits", "distorted guitar loop"],
    "drum and bass": ["Rhodes chords", "jazz guitar licks", "vibraphone", "chopped soul vocals", "flute", "strings"],
    "heavy drum and bass": ["dark choir", "sirens", "distorted guitar", "orchestral hits"],
    "rock": ["Hammond organ", "piano", "tambourine", "slide guitar", "string section"],
    "indie rock": ["glockenspiel", "analog synth", "trumpet", "handclaps", "Farfisa organ"],
    "pop punk": ["synth lead", "glockenspiel", "handclaps", "organ"],
    "metal": ["orchestral strings", "choir", "church organ", "industrial synth", "acoustic guitar intro"],
    "edm": ["piano chords", "vocal chops", "plucked strings", "steel drums", "trumpet hook"],
    "deep house": ["saxophone licks", "congas", "Rhodes chords", "flute", "muted guitar", "vibraphone"],
    "french house": ["disco strings", "clavinet", "brass stabs", "Rhodes chords", "talkbox"],
    "techno": ["metallic percussion", "dub chords", "acid line", "eerie strings"],
    "uk garage": ["organ stabs", "vibraphone", "strings", "chopped vocals", "harp"],
    "synthwave": ["electric guitar solo", "saxophone", "arpeggios", "electronic toms", "choir pads"],
    "funk": ["talkbox", "flute", "Hammond organ", "congas", "Moog lead"],
    "disco": ["horn stabs", "congas", "clavinet", "vibraslap", "piano"],
    "r&b": ["saxophone", "harp", "nylon guitar", "sub bass", "strings", "talkbox"],
    "soul": ["tambourine", "strings", "electric guitar licks", "piano", "vibraphone"],
    "afrobeats": ["saxophone", "talking drum", "marimba", "flute", "horns"],
    "reggaeton": ["nylon guitar", "trumpets", "timbales", "steel drums", "accordion"],
    "reggae": ["melodica", "horn section", "piano skank", "nyabinghi drums", "clavinet"],
    "country": ["fiddle", "banjo", "harmonica", "mandolin", "dobro", "piano"],
    "acoustic folk": ["cello", "harmonica", "mandolin", "accordion", "banjo", "whistling"],
    "blues": ["harmonica", "barroom piano", "saxophone", "slide guitar"],
    "jazz": ["saxophone", "muted trumpet", "vibraphone", "guitar", "clarinet"],
    "bossa nova": ["flute", "strings", "vibraphone", "muted trumpet", "Rhodes"],
    "lo-fi hip hop": ["muted trumpet", "nylon guitar", "vibraphone", "rain sounds", "flute", "kalimba"],
    "ambient": ["cello", "distant guitar", "singing bowls", "field recordings", "harp"],
    "cinematic orchestral": ["choir", "solo piano", "taiko drums", "harp", "solo violin"],
    "polka": ["clarinet", "fiddle", "trumpet", "glockenspiel"],
}

VOICES = ["warm low female vocal", "airy high female vocal", "raspy soulful female vocal", "gentle conversational male vocal", "deep baritone male vocal",
          "falsetto male vocal", "gritty raspy male vocal", "close double-tracked female vocal"]
COLOURS = (["tape-warm and close", "wide and airy", "small-room, late at night", "hazy and washed out", "clean and spacious", "old record warmth"],
           ["punchy and dry", "big and wide", "gritty and saturated", "glossy modern mix", "raw live take", "minimal with lots of space"])


def names_in(text: str) -> set[str]:
    """Our words for the instruments mentioned in a description."""
    return {rules_parser.INSTRUMENT_NAMES[m[1]] for m in rules_parser.INSTRUMENT_RE.finditer(text.lower())}


def banned_in(text: str, exclusions) -> bool:
    low, bans = text.lower(), {n for x in exclusions for n in family(x)}
    return bool(names_in(text) & bans) or any(x.lower() in low for x in exclusions)


def choose(options: list[str], kind: str, taste: Taste, rng: random.Random) -> str:
    if rng.random() < EXPLORE:
        return rng.choice(options)
    return rng.choices(options, [taste.weight(f"{kind}:{x}") for x in options])[0]


def settle_genre(state: StationState, taste: Taste, rng: random.Random, recent: list[str] = ()) -> StationState:
    """The "for you" station plays a bit of everything, so every song needs a real genre. Whatever the listener asked for on top stays."""
    if state.blend:
        return led(state, recent, rng)
    if state.genre != FOR_YOU:
        return state
    fitting = [g for g, x in GENRES.items() if g not in list(recent)[-3:] and g not in PUT_AWAY
               and (state.bpm == USUAL_BPM or 0.75 < x.bpm / state.bpm < 1.33)
               and not any(banned_in(g, [e]) for e in state.exclusions)
               and not any(c in x.moods for m in state.moods for c in OPPOSITES.get(m, []))]
    genre = choose(fitting or list(GENRES), "genre", taste, rng)
    g = GENRES[genre]
    instruments = [i for i in dict.fromkeys([*g.instruments, *state.instruments]) if not banned_in(i, state.exclusions)]
    return state.model_copy(update={"genre": genre, "bpm": g.bpm if state.bpm == USUAL_BPM else state.bpm, "key": g.key if state.key == USUAL_KEY else state.key,
                                    "moods": state.moods or tuple(g.moods), "instruments": tuple(instruments)})


def vary(state: StationState, rng: random.Random) -> StationState:
    """Small steps in tempo and key, so an hour of radio isn't one long song."""
    note, mode = state.key.split()
    step = rng.choice(STEPS)
    flats = {"C#": "Db", "D#": "Eb", "G#": "Ab", "A#": "Bb"}
    sharp = {v: k for k, v in flats.items()}.get(note, note)
    moved = NOTE_NAMES[(NOTE_NAMES.index(sharp) + step) % 12] if sharp in NOTE_NAMES else note
    return state.model_copy(update={"bpm": round(state.bpm * rng.uniform(0.96, 1.04)), "key": f"{flats.get(moved, moved) if step else note} {mode}"})


def arrange(state: StationState, taste: Taste, rng: random.Random) -> Arrangement:
    """One song's worth of choices, for a station with a real genre."""
    genre = genre_of(state)
    soft, hard = len(SOFT & set(state.moods)), len(HARD & set(state.moods))
    feel = 0 if soft > hard else 1 if hard > soft else rng.randrange(2)
    parts = {}
    for i in state.instruments:
        # The genre's own way of playing it is always one of the options
        usual = genre.detail.get(i) if genre else None
        if usual and state.blend:  # a mix is recognised by what is typical of each side
            parts[i] = usual
            continue
        options = [*([usual, usual] if usual else []), *KINDS.get(i, ([i], [i]))[feel]]
        parts[i] = choose([x for x in options if not banned_in(x, state.exclusions)] or [i], "part", taste, rng)
    # Several unusual instruments at once drown each other out, so they take turns: one song each
    extra = [i for i in state.instruments if not genre or i not in genre.instruments]
    wanted = {i: w for i, w in state.balance if i in state.instruments}
    star = state.lead or (rng.choices(list(wanted), list(wanted.values()))[0] if wanted else rng.choice(extra) if extra else "")
    playing = set(state.instruments) | names_in(" ".join(parts.values()))
    guests = [x for g in [n for n, _ in state.blend] or [state.genre] for x in GUESTS.get(g, []) if not names_in(x) & playing and not banned_in(x, state.exclusions)]
    voice = ""
    if state.has_vocals and state.singer == "any" and rng.random() < OTHER_VOICE and not (genre and "rap" in genre.voice):
        voice = choose(VOICES, "voice", taste, rng)
    return Arrangement(parts=parts, guest=choose(guests, "guest", taste, rng) if guests and not star and rng.random() < GUEST else "", voice=voice, star=star,
                       colour=choose(COLOURS[feel], "colour", taste, rng))


def allowed(words: str, state: StationState, star: str = "") -> bool:
    """Whether the songwriter's own arrangement respects what the listener asked for: no banned sound, and the one in front is in it."""
    lead = (state.lead or star).lower()
    return bool(words) and not banned_in(words, state.exclusions) and (not lead or lead in words.lower() or bool(family(lead) & names_in(words)))
