"""Which genres and instruments can be added on the mixer: those the music model has seen often enough to know.

ACE-Step comes with the style descriptions it was trained on (MIT licence). This counts the separate styles in them, leaves out
the words that aren't styles, and notes which of our own genres each one is found next to. Run it again after changing the lists:

    .venv/Scripts/python scripts/build_styles.py
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict
from math import log
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.artists import find_artist  # noqa: E402
from app.genres import FOR_YOU, GENRES, INSTRUMENTS  # noqa: E402
from app.safety import problem  # noqa: E402

VOCABULARY = Path(os.environ.get("ACESTEP_HOME", ROOT.parent / "ACE-Step-1.5")) / "acestep" / "genres_vocab.txt"
OFTEN, HEARD_OF = 10, 8  # how many descriptions a genre has to be in, and an instrument

# Moods, places, languages, eras and other words that say nothing on their own about how a song should sound
NOT_A_STYLE = set("""cinematic theatrical acoustic retro melancholic atmospheric instrumental festive ethereal bilingual spiritual upbeat novelty emotional devotional brazilian epic
anthemic vintage dreamy turkish arabic modern traditional accordion playful romantic russian soulful futuristic quirky aggressive dark club whimsical tribal punjabi persian caribbean jazzy patriotic
multilingual mediterranean chinese educational italian energetic melodic spanish dramatic comedic guzheng exotica javanese holiday brass world live christian party halloween oriental european
cartoon nostalgic indian kawaii meditative satirical minimalist sacred fantasy mandarin indonesian azerbaijani tamil french uplifting celebratory piano festival sundanese japanese protest gothic rage urban
90s 80s 2000s y2k greek ethnic introspective mystical german portuguese romanian underground dutch western andean vietnamese filipino noir sinhala hawaiian sentimental 古风 dystopian duet ukulele hypnotic groove
ritualistic hǎnmài 喊麦 nepali inspirational alternative political progressive vocal horror polyrhythmic bengali hindi narrative percussion telugu contemporary mongolian medieval motivational hebrew baritone
meme emotive swedish eclectic mandolin moody heroic kurdish eastern pahari polish nordic shehnai percussive martial ritual malay thai smooth spooky ukrainian raw sitar minimal acid dhol virtuosic armenian malayalam
militant cartoonish anthem mythological revolutionary cheerful flute shakuhachi mashup czech israeli karaoke gritty folkloric hymn rhythmic funky jingle vibraphone arpeggiated workout darbuka tabla duduk ney
taiko choir cello erhu bansuri dholak oud estrada artcore gufeng guofeng gǔfēng christmas opera operatic choral experimental fusion glitch dance latin classical orchestral synth tropical country-western
korean cantonese soviet islamic hungarian norwegian danish finnish tibetan kazakh swahili tagalog khmer hybrid global march bass violin future arcade sensual pastoral eerie carnival circus comedy musette drill crooner electronica electro
traditional melayu hokkien azeri bilingual""".split())
NOT_ENDING_IN = set("""style influenced flavor infused inspired driven based bending tonality hitting listening performance energy era word patois pidgin español live opening thriller movie storm cultural digital 2000s 90s tempo up
american asian african european indian mexican japanese chinese caribbean cuban creole vocal traditional contemporary christian christmas year guitar piano flute percussion zither saz pan accordion influence coast south orleans indonesian vietnamese arabic brazilian spanish hall acoustic melayu malay hokkien bit garde mc rhythm anime western eastern latin romance opera fantasy crossover box choir vocals influences instrumental""".split())
MISREAD = {"children's", "chill", "fairytale", "auto-tune", "educational", "beatbox", "gamelan", "alternative", "pop song", "dance music", "new year", "spoken word", "live band", "music", "electronic music", "world music", "party music", "love song", "folk music", "theme song"}

# Worth looking for among the descriptions, under the name we'd use
LOOKED_FOR = ["cello", "violin", "fiddle", "harp", "sitar", "mandolin", "marimba", "vibraphone", "kalimba", "ukulele", "oud", "erhu", "koto", "guzheng", "tabla", "music box", "ney", "duduk", "shakuhachi", "taiko", "choir",
              "steel pan", "clarinet", "harpsichord", "glockenspiel", "bagpipes", "bansuri", "gamelan", "dhol", "darbuka", "saz", "qanun", "dizi", "shehnai", "beatbox", "spanish guitar", "theremin", "trombone", "violin", "melodica",
              "didgeridoo", "djembe", "shamisen", "pan flute", "pipa", "charango", "bouzouki", "santoor", "sarod", "zurna", "handpan", "whistling"]

# The last word usually says what kind of thing it is
ENDINGS = {"pop": "pop", "rock": "rock", "metal": "metal", "metalcore": "metal", "punk": "pop punk", "rap": "chill rap", "hop": "chill rap", "bap": "chill rap", "trap": "trap", "drill": "trap", "folk": "acoustic folk", "house": "deep house",
           "techno": "techno", "trance": "edm", "edm": "edm", "jazz": "jazz", "swing": "jazz", "funk": "funk", "soul": "soul", "gospel": "soul", "r&b": "r&b", "disco": "disco", "ambient": "ambient", "reggae": "reggae", "blues": "blues",
           "country": "country", "reggaeton": "reggaeton", "wave": "synthwave", "orchestral": "cinematic orchestral", "soundtrack": "cinematic orchestral", "score": "cinematic orchestral", "polka": "polka", "garage": "uk garage", "ballad": "pop", "chanson": "acoustic folk", "schlager": "pop", "electronic": "edm",
           "dance": "edm", "mandopop": "pop", "cantopop": "pop"}
TOO_BROAD = {"cinematic", "orchestral", "classical", "electronic", "latin", "dance music", "indie", "house"}  # next to everything, so they say little
# Where the counting gets it wrong
BETTER = {"big band": "jazz", "jazz fusion": "jazz", "video game": "edm", "video game music": "edm", "industrial": "techno", "anime": "pop", "anime theme": "pop", "vocaloid": "pop",
          "flamenco": "acoustic folk", "hyperpop": "edm", "happy hardcore": "edm", "children's music": "pop", "psychedelic": "indie rock", "balkan": "polka", "balkan brass": "polka", "cyberpunk": "synthwave", "witch house": "trap",
          "hardcore": "edm", "uk hardcore": "edm", "digital hardcore": "heavy drum and bass", "electronic dance": "edm", "eurodance": "edm", "klezmer": "polka", "ragtime": "jazz", "new jack swing": "r&b", "trip-hop": "lo-fi hip hop",
          "tango": "acoustic folk", "bolero": "bossa nova", "bachata": "reggaeton", "ska": "reggae", "gamelan": "ambient", "qawwali": "soul", "darkwave": "synthwave", "ebm": "techno", "skiffle": "acoustic folk", "swing": "jazz",
          "worship": "soul", "christian worship": "soul", "indie dance": "disco", "hardcore punk": "pop punk", "breakbeat": "drum and bass", "dub techno": "techno", "forró": "acoustic folk", "fado": "acoustic folk"}


def plain(text: str) -> str:
    return re.sub(r"[^\w&]", "", text)


def styles(line: str) -> set[str]:
    return {t for x in line.lower().split(",") if (t := " ".join(x.split()))}


def is_a_style(name: str) -> bool:
    words = re.split(r"[ -]", name)
    return (2 < len(name) <= 28 and len(words) <= 3 and name not in NOT_A_STYLE | MISREAD and not (len(words) > 1 and words[-1] in NOT_ENDING_IN) and not all(w in NOT_A_STYLE for w in words)
            and re.fullmatch(r"[^\W_][^\W_'&. -]*(?:[ '&.-]+[^\W_]+)*", name) is not None and not problem(name, clean=True) and not find_artist(name))


def build(lines: list[str]) -> dict:
    counts = Counter(t for x in lines for t in styles(x))
    spelt = defaultdict(Counter)  # "dream pop" and "dream-pop" are one
    for name, n in counts.items():
        spelt[plain(name)][name] += n
    ours = {plain(a): g for g, x in GENRES.items() for a in (g, *x.names)}
    telling = {k: g for k, g in ours.items() if k not in {plain(x) for x in TOO_BROAD}}
    beside, among = defaultdict(Counter), Counter()
    for x in lines:
        here = {plain(t) for t in styles(x)}
        near = {telling[t] for t in here if t in telling}
        among.update(near)
        for t in here - ours.keys():
            beside[t].update(near)
    genres = []
    for key, names in spelt.items():
        name, n = names.most_common(1)[0][0], sum(names.values())
        if n < OFTEN or key in ours or name == FOR_YOU or not is_a_style(name):
            continue
        by_name = next((g for a, g in sorted(ours.items(), key=lambda p: -len(p[0])) if len(a) > 3 and key.endswith(a)), None) or ENDINGS.get(re.split(r"[ -]", name)[-1])
        by_company = max(beside[key], key=lambda g: beside[key][g] * log(len(lines) / among[g]), default="pop")
        genres.append((n, name, BETTER.get(name) or by_name or by_company))
    text = "\n".join(lines).lower()
    instruments = [(len(re.findall(rf"\b{re.escape(i)}s?\b", text)), i) for i in dict.fromkeys(LOOKED_FOR) if i not in INSTRUMENTS]
    return {"about": "Made by scripts/build_styles.py from the styles ACE-Step 1.5 was trained on. Best known first. Each genre with the one of ours it is closest to.",
            "genres": {name: near for _, name, near in sorted(genres, key=lambda x: (-x[0], x[1]))}, "instruments": [i for n, i in sorted(instruments, reverse=True) if n >= HEARD_OF]}


if __name__ == "__main__":
    found = build(VOCABULARY.read_text(encoding="utf-8").splitlines())
    (ROOT / "assets" / "styles.json").write_text(json.dumps(found, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(found["genres"]), "genres,", len(found["instruments"]), "instruments")
