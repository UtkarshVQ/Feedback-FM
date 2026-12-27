"""Starting points for each genre. Edit freely: used when a listener switches genre."""

from typing import NamedTuple

FOR_YOU = "for you"  # not a genre: a bit of everything, leaning towards what the listener likes


class Genre(NamedTuple):
    names: list[str]  # other names people use
    bpm: int
    key: str
    moods: list[str]
    instruments: list[str]
    # What the music model is told. Don't name melodic instruments here: a listener
    # may have asked for them to go, and the station's own list is added anyway.
    sound: str
    voice: str
    # How each instrument is played in this genre. Vivid, specific words make better songs.
    detail: dict[str, str] = {}


GENRES = {
    "pop": Genre(["radio pop", "top 40", "dance pop", "chart music"], 116, "C major", ["happy"], ["synth", "bass", "drums"],
                 "upbeat radio pop, huge singalong chorus", "bright confident female lead vocal, stacked harmonies",
                 {"synth": "glittering synth hook", "bass": "bouncy bass", "drums": "big clap-heavy drums"}),
    "chill rap": Genre(["rap", "hip hop", "hip-hop", "chill hip hop", "boom bap", "jazz rap"], 86, "D minor", ["relaxed"],
                       ["electric piano", "bass", "drums"],
                       "chill jazzy rap, laid-back head-nodding groove",
                       "relaxed deadpan male rapper, soft sung female hook",
                 {"electric piano": "mellow Rhodes loop", "bass": "round warm bass", "drums": "dusty boom bap drums"}),
    "trap": Genre(["trap music", "drill"], 142, "C# minor", ["dark"], ["synth bass", "synth", "drums"],
                  "moody melodic trap, half-time bounce", "melodic male rap vocal, light autotune, ad-libs",
                 {"synth": "eerie bell melody", "synth bass": "sliding 808 bass", "drums": "crisp rolling hi-hats"}),
    "drum and bass": Genre(["liquid drum and bass", "liquid dnb", "liquid", "drum & bass", "drum n bass", "dnb", "d&b"],
                           174, "F minor", ["dreamy"], ["synth pads", "piano", "synth bass", "drums"],
                           "liquid drum and bass, flowing, soulful and weightless, soft warm mix",
                           "airy soulful female vocal with long reverb",
                 {"synth pads": "lush airy pads", "piano": "soulful piano chords", "synth bass": "smooth deep sub bass", "drums": "soft rolling breakbeats with gentle rounded hi-hats"}),
    "heavy drum and bass": Genre(["neurofunk", "jump up", "jungle", "heavy dnb"], 174, "E minor", ["aggressive"],
                                 ["synth bass", "synth", "drums"],
                                 "heavy dancefloor drum and bass, huge drops", "commanding vocal hook, MC shouts",
                 {"synth bass": "growling reese bass", "synth": "alarm-like synth stabs", "drums": "hard-hitting breakbeats"}),
    "rock": Genre(["alt rock", "alternative rock", "radio rock", "surf rock"], 128, "E major", ["energetic"],
                  ["electric guitar", "bass", "drums"],
                  "anthemic stadium rock, quiet verses and a huge chorus", "powerful slightly raspy male lead vocal",
                 {"electric guitar": "crunchy overdriven guitars", "bass": "driving bass", "drums": "huge live drums"}),
    "indie rock": Genre(["indie", "indie pop"], 122, "A major", ["nostalgic"], ["electric guitar", "bass", "drums"],
                        "jangly indie rock, danceable live groove, warm and slightly rough", "conversational lead vocal, group backing vocals",
                 {"electric guitar": "jangly chorus guitars", "bass": "melodic bass", "drums": "danceable live drums"}),
    "pop punk": Genre(["punk"], 165, "A major", ["energetic"], ["electric guitar", "bass", "drums"],
                      "fast pop punk, shout-along chorus", "energetic youthful lead vocal, gang vocals",
                 {"electric guitar": "crunchy guitars", "drums": "fast live drums"}),
    "metal": Genre(["heavy metal", "commercial metal", "radio metal", "hard rock", "metalcore", "nu metal"], 138, "D minor", ["aggressive"],
                   ["electric guitar", "bass", "drums"],
                   "epic commercial metal, soaring melodic chorus",
                   "powerful melodic male vocal, gritty shouts in the verses",
                 {"electric guitar": "heavy palm-muted guitars and a soaring solo", "drums": "pounding double kick drums"}),
    "edm": Genre(["electronic", "dance music", "future bass", "big room", "trance"], 126, "G minor", ["energetic"], ["synth", "synth bass", "drums"],
                 "festival dance anthem, rising build-ups, euphoric melodic drop", "emotive female vocal, chopped vocal hook",
                 {"synth": "euphoric supersaw lead", "synth bass": "pumping bass", "drums": "festival drums"}),
    "deep house": Genre(["house"], 124, "A minor", ["warm"], ["drums", "synth bass", "organ"],
                        "deep house, four on the floor, night club groove", "soulful smooth vocal"),
    "french house": Genre(["french touch", "filter house", "filtered house", "disco house", "electro house"], 118, "F# minor", ["happy"],
                          ["vocoder", "electric guitar", "synth bass", "drums"],
                          "French house, filtered disco loop, pumping compressed groove, glossy retro-futuristic dance floor",
                          "smooth lead vocal answered by a robotic vocoder hook",
                          {"electric guitar": "chopped funk guitar", "synth bass": "round octave bass", "drums": "four on the floor drums"}),
    "techno": Genre([], 132, "F minor", ["dark"], ["drums", "synth bass", "synth"],
                    "driving warehouse techno, hypnotic pulse", "sparse whispered vocal phrases"),
    "uk garage": Genre(["garage", "2-step", "two step"], 132, "G minor", ["smooth"], ["synth bass", "electric piano", "drums"],
                       "UK garage, shuffling swung two-step beat, late night city feel", "silky R&B vocal, chopped vocal samples"),
    "synthwave": Genre(["retrowave", "outrun"], 100, "C minor", ["nostalgic"], ["synth", "synth bass", "drums"],
                       "1980s synthwave, gated reverb, neon night drive", "wistful lead vocal with wide reverb"),
    "funk": Genre(["funky"], 108, "E minor", ["energetic"], ["bass", "electric guitar", "drums", "horns", "clavinet"],
                  "1970s funk, tight dry pocket groove", "charismatic soulful lead vocal, call and response backing vocals",
                 {"bass": "slap bass", "electric guitar": "wah guitar", "drums": "tight dry drums", "horns": "punchy horn section"}),
    "disco": Genre(["nu disco"], 118, "C minor", ["happy"], ["bass", "drums", "strings", "electric guitar"],
                   "glittering disco, four on the floor, dance floor groove", "joyful diva vocal, group harmonies",
                 {"bass": "octave-jumping bass", "drums": "four on the floor drums", "strings": "sweeping disco strings", "electric guitar": "choppy rhythm guitar"}),
    "r&b": Genre(["rnb", "r and b", "slow jam"], 84, "D minor", ["smooth"], ["electric piano", "bass", "drums"],
                 "slow jam R&B", "smooth soulful male vocal",
                 {"electric piano": "warm electric piano", "bass": "deep bass", "drums": "finger snaps"}),
    "soul": Genre(["motown"], 96, "A minor", ["warm"], ["organ", "bass", "drums", "horns"],
                  "classic soul, live room warmth", "big gospel-tinged lead vocal",
                 {"organ": "churchy organ", "horns": "bright horn stabs", "drums": "warm live drums"}),
    "afrobeats": Genre(["afrobeat", "afro pop", "afropop", "amapiano"], 104, "F# minor", ["happy"], ["percussion", "synth bass", "electric guitar", "drums"],
                       "sunny afrobeats, syncopated bouncing rhythm, summer party", "relaxed melodic male vocal, group responses",
                 {"percussion": "log drums and shakers", "electric guitar": "sunny highlife guitar", "synth bass": "bouncing bass"}),
    "reggaeton": Genre(["latin pop", "latin", "dembow"], 94, "B minor", ["energetic"], ["synth bass", "synth", "percussion", "drums"],
                       "reggaeton, dembow rhythm, hot night club", "confident melodic lead vocal",
                 {"synth bass": "heavy sub bass", "synth": "plucky synth melody", "drums": "dembow drums"}),
    "reggae": Genre(["dub"], 76, "A minor", ["relaxed"], ["electric guitar", "bass", "drums", "organ"],
                    "roots reggae, offbeat skank, sunny", "easy-going lead vocal, warm harmonies"),
    "country": Genre([], 90, "G major", ["warm"], ["acoustic guitar", "pedal steel", "bass", "drums"],
                     "modern radio country, storytelling", "heartfelt lead vocal with a slight twang",
                 {"drums": "brushed drums", "pedal steel": "weeping pedal steel"}),
    "acoustic folk": Genre(["folk"], 92, "G major", ["warm"], ["acoustic guitar"],
                           "intimate folk song", "soft close-up lead vocal, gentle harmonies"),
    "blues": Genre([], 80, "E minor", ["sad"], ["electric guitar", "bass", "drums", "organ"],
                   "slow electric blues, smoky bar", "gravelly lead vocal"),
    "jazz": Genre(["jazzy", "bebop"], 132, "Bb major", ["warm"], ["piano", "upright bass", "drums"],
                  "swinging jazz, small club recording", "smoky crooning vocal"),
    "bossa nova": Genre(["bossa"], 125, "D minor", ["relaxed"], ["acoustic guitar", "percussion", "piano"],
                        "bossa nova, gentle sway", "soft breathy vocal"),
    "lo-fi hip hop": Genre(["lofi", "lo-fi", "lo fi", "study beats"], 78, "F major", ["relaxed"], ["electric piano", "drums", "upright bass"],
                           "lo-fi hip hop, dusty beat, vinyl crackle", "sleepy soft vocal"),
    "ambient": Genre([], 60, "D major", ["calm"], ["synth pads", "piano"],
                     "ambient, slow evolving, spacious", "distant wordless vocal textures"),
    "cinematic orchestral": Genre(["cinematic", "orchestral", "film score", "classical"], 72, "C minor", ["dramatic"], ["strings", "brass", "timpani"],
                                  "cinematic orchestral, slow build, wide concert hall", "operatic choir and soaring solo vocal"),
    "polka": Genre([], 140, "C major", ["playful"], ["accordion", "tuba", "drums"], "stomping polka, circus energy", "theatrical lead vocal"),
}

# instrument: other names people use
INSTRUMENTS = {
    "drums": ["drum", "drumming", "drum kit", "beats", "kick", "snare", "hi-hats", "hi hats", "cymbals"],
    "percussion": ["perc", "shaker", "bongos", "congas", "claps", "finger snaps", "cowbell"],
    "timpani": [],
    "electric piano": ["rhodes", "wurlitzer", "e-piano"],
    "piano": ["grand piano"],
    "clavinet": ["clav"],
    "organ": ["hammond"],
    "accordion": [],
    "acoustic guitar": ["fingerpicked guitar", "nylon guitar"],
    "electric guitar": ["wah guitar", "distorted guitar", "guitar solo"],
    "guitar": ["guitars"],
    "pedal steel": [],
    "bass": ["bassline", "bass guitar", "slap bass"],
    "upright bass": ["double bass"],
    "synth bass": ["sub bass", "808", "808s"],
    "synth": ["synths", "synthesizer", "synthesizers", "arpeggios"],
    "synth pads": ["pads", "pad"],
    "strings": ["violin", "violins", "cello", "string section"],
    "horns": ["horn section", "horn", "trumpets"],
    "brass": [],
    "saxophone": ["sax"],
    "trumpet": [],
    "flute": [],
    "banjo": [],
    "tuba": [],
    "harmonica": [],
    "vocoder": ["vocoders", "talkbox", "talk box", "robot voice", "robot voices", "robotic voice", "robotic vocals", "robot vocals",
                "autotune", "auto-tune", "auto tune"],
}

# How the page lays them out. "guitar" is left out: it is only a word for either kind
INSTRUMENT_GROUPS = {
    "Rhythm": ["drums", "percussion", "timpani"],
    "Bass": ["bass", "upright bass", "synth bass"],
    "Keys": ["piano", "electric piano", "organ", "clavinet", "accordion"],
    "Guitars": ["acoustic guitar", "electric guitar", "pedal steel", "banjo"],
    "Synths": ["synth", "synth pads", "vocoder"],
    "Strings and wind": ["strings", "saxophone", "trumpet", "horns", "brass", "flute", "tuba", "harmonica"],
}
# Often missing from the finished song when asked for, see docs/PLAN.md, Instruments
HIT_OR_MISS = {"pedal steel", "horns", "vocoder", "tuba", "upright bass", "organ", "synth pads", "strings", "clavinet"}

# The music model adds a beat whatever we say, so these can be turned down but not banned
ALWAYS_AROUND = {"drums", "percussion", "timpani"}

# Banning the first word bans everything in its list too
FAMILIES = {
    "drums": ["percussion", "timpani"],
    "percussion": ["drums", "timpani"],
    "guitar": ["acoustic guitar", "electric guitar", "pedal steel"],
    "bass": ["upright bass", "synth bass"],
    "piano": ["electric piano"],
    "synth": ["synth pads", "synth bass"],
    "horns": ["trumpet", "saxophone", "brass"],
    "brass": ["trumpet", "horns", "tuba"],
}

# mood: other names people use
MOODS = {
    "relaxed": ["chill", "chilled", "chiller", "laid back", "laid-back", "mellow", "mellower"],
    "calm": ["calmer", "peaceful", "soothing", "gentle", "gentler", "soft", "softer", "quiet", "quieter"],
    "energetic": ["energy", "upbeat", "hype", "lively", "pumped"],
    "happy": ["happier", "cheerful", "joyful", "sunny", "brighter", "uplifting"],
    "sad": ["sadder", "melancholy", "melancholic", "moody", "heartbroken"],
    "dark": ["darker", "ominous", "spooky", "creepy"],
    "warm": ["warmer", "warmth", "cozy", "cosy"],
    "dreamy": ["dreamier", "ethereal", "floaty", "spacey"],
    "dramatic": ["epic", "intense"],
    "aggressive": ["angry", "heavier", "harder"],
    "nostalgic": ["retro", "vintage"],
    "romantic": ["sexy"],
    "playful": ["silly", "goofy", "quirky"],
    "smooth": ["smoother"],
}

# Asking for one of these drops the ones it clashes with
OPPOSITES = {
    "relaxed": ["energetic", "aggressive"], "calm": ["energetic", "aggressive", "dramatic"],
    "energetic": ["relaxed", "calm"], "aggressive": ["relaxed", "calm", "smooth"],
    "happy": ["sad", "dark"], "sad": ["happy", "playful"], "dark": ["happy", "playful"],
    "playful": ["sad", "dark"], "dramatic": ["calm"], "smooth": ["aggressive"],
}


# What the listener added: see own.py. It is put into the tables above, so everything else treats it like the rest
NEAREST: dict[str, str] = {}  # each added genre, and the one of ours it is closest to
PUT_AWAY: set[str] = set()    # added once and taken off the mixer again. Old songs and stations may still need it
ADDED = "Added by you"        # its group of instruments


def family(name: str) -> set[str]:
    return {name, *FAMILIES.get(name, [])}


NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
