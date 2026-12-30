"""What people mean by "something like <artist>": a genre and a sound, never the artist.

We don't imitate real artists. The name is turned into a description here and goes
no further: not into the music model's prompt, the lyrics or the RJ's lines.
Gemini knows far more names; this list is for when it is not available, and to
double-check what it writes.
"""

import re

# name: (genre, how it sounds)
ARTISTS = {
    "daft punk": ("french house", "filtered disco loops, robotic vocoder hook"),
    "justice": ("french house", "distorted electro bass, choir stabs"),
    "kraftwerk": ("techno", "minimal retro synths, robotic vocoder"),
    "the weeknd": ("synthwave", "dark glossy 80s pop, soaring falsetto"),
    "taylor swift": ("pop", "diary-like storytelling, bright guitars and synths"),
    "billie eilish": ("pop", "hushed close-up vocal, sparse deep bass"),
    "dua lipa": ("disco", "sleek modern dance pop, strutting bassline"),
    "michael jackson": ("funk", "tight 80s dance pop, snappy vocal ad-libs"),
    "prince": ("funk", "slinky synth funk, falsetto, flashy guitar"),
    "bruno mars": ("funk", "retro party funk, slick group vocals"),
    "abba": ("disco", "stacked harmonies, piano-led euro pop"),
    "bee gees": ("disco", "falsetto harmonies, strutting groove"),
    "queen": ("rock", "theatrical stacked harmonies, soaring guitar solo"),
    "coldplay": ("rock", "shimmering piano, wide open chorus"),
    "arctic monkeys": ("indie rock", "swaggering riffs, sharp talky verses"),
    "the strokes": ("indie rock", "tight interlocking guitars, cool filtered vocal"),
    "tame impala": ("indie rock", "psychedelic phaser guitars, dreamy falsetto"),
    "nirvana": ("rock", "raw grunge guitars, quiet verse and loud chorus"),
    "radiohead": ("indie rock", "uneasy electronic textures, fragile falsetto"),
    "blink-182": ("pop punk", "bratty vocals, racing drums"),
    "blink 182": ("pop punk", "bratty vocals, racing drums"),
    "green day": ("pop punk", "punchy power chords"),
    "metallica": ("metal", "galloping thrash riffs"),
    "linkin park": ("metal", "electronic textures, rapped verses and a sung chorus"),
    "rammstein": ("metal", "industrial marching riffs, deep commanding vocal"),
    "eminem": ("chill rap", "rapid intricate internal rhymes, piano loop"),
    "kendrick lamar": ("chill rap", "dense storytelling rap, jazzy live band"),
    "kanye west": ("chill rap", "chopped soul loops, grand choir"),
    "drake": ("trap", "moody spacious beat, half-sung rap"),
    "travis scott": ("trap", "dark psychedelic synths, heavy autotune"),
    "mf doom": ("chill rap", "dusty loops, dense offbeat rhymes"),
    "tyler the creator": ("chill rap", "warm jazzy chords, crunchy synths"),
    "nujabes": ("lo-fi hip hop", "jazzy piano loop, soft drums"),
    "skrillex": ("edm", "aggressive growling bass drops"),
    "avicii": ("edm", "folk-like melody over a festival drop"),
    "deadmau5": ("edm", "long hypnotic progressive build-ups"),
    "calvin harris": ("edm", "sunny piano house, big vocal hook"),
    "fred again": ("uk garage", "chopped emotional vocal samples"),
    "burial": ("uk garage", "ghostly vocal samples, vinyl crackle, rain"),
    "the prodigy": ("heavy drum and bass", "snarling breakbeats, shouted hooks"),
    "pendulum": ("heavy drum and bass", "rock guitars over fast breakbeats"),
    "chase and status": ("heavy drum and bass", "huge basslines, reggae-style MC"),
    "aphex twin": ("ambient", "warped analogue synths, glitchy drums"),
    "brian eno": ("ambient", "slow drifting tones"),
    "hans zimmer": ("cinematic orchestral", "pulsing low strings, huge brass"),
    "bob marley": ("reggae", "warm harmonies, hopeful feel"),
    "bad bunny": ("reggaeton", "deep laid-back vocal, moody synths"),
    "burna boy": ("afrobeats", "smooth deep vocal, horn stabs"),
    "wizkid": ("afrobeats", "breezy melodic vocal"),
    "frank ocean": ("r&b", "hazy guitars, intimate confessional vocal"),
    "sza": ("r&b", "loose conversational vocal, soft guitars"),
    "beyonce": ("r&b", "commanding vocal runs, crisp stacked harmonies"),
    "d'angelo": ("r&b", "loose behind-the-beat neo soul groove"),
    "stevie wonder": ("soul", "funky clavinet, joyful harmonica"),
    "aretha franklin": ("soul", "gospel piano, mighty vocal"),
    "amy winehouse": ("soul", "retro horns, smoky heartbroken vocal"),
    "johnny cash": ("country", "chugging train rhythm, deep plain-spoken vocal"),
    "dolly parton": ("country", "bright picking, sweet lively vocal"),
    "bob dylan": ("acoustic folk", "strummed guitar, wordy storytelling"),
    "miles davis": ("jazz", "muted trumpet, cool spacious modal playing"),
    "frank sinatra": ("jazz", "big band swing, suave crooning"),
}

_PATTERN = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in sorted(ARTISTS, key=len, reverse=True)) + r")(?:'s)?(?![\w-])", re.IGNORECASE)
_WORDS = {"justice", "prince", "queen", "burial", "pendulum", "nirvana"}  # also ordinary words
_LIKE = re.compile(r"(?i)\b(?:like|by|from|vibes?|style|sound(?:s|ing)?|esque|play|some)\b")


def find_artist(text: str) -> tuple[str, str, str] | None:
    """(the words used, genre, sound) for the first artist named, or None."""
    for m in _PATTERN.finditer(text):
        name = m[1].lower()
        if name in _WORDS and not (m[1][0].isupper() or _LIKE.search(text)):
            continue
        return m[0], *ARTISTS[name]
    return None


def without_artists(text: str) -> str:
    """Take known names out of a style description."""
    text = _PATTERN.sub(lambda m: m[0] if m[1].lower() in _WORDS and not m[1][0].isupper() else "", text)
    text = re.sub(r"(?i)\b(?:in the style of|similar to|inspired by|sounds? like|like)\s*(?=,|\.|$)", "", text)
    return re.sub(r"\s*,\s*(?:,\s*)*", ", ", re.sub(r"\s+", " ", text)).strip(" ,")
