"""Starting points for each genre. Edit freely: used when a listener switches genre."""

from typing import NamedTuple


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


GENRES = {
    "pop": Genre(["radio pop", "top 40", "dance pop", "chart music"], 116, "C major", ["happy"], ["synth", "bass", "drums"],
                 "modern radio pop, huge singalong chorus, punchy beat", "bright confident female lead vocal, stacked harmonies"),
    "chill rap": Genre(["rap", "hip hop", "hip-hop", "chill hip hop", "boom bap", "jazz rap"], 86, "D minor", ["relaxed"],
                       ["electric piano", "bass", "drums"],
                       "chill melodic rap, laid-back head-nodding boom bap beat, warm jazzy samples",
                       "smooth relaxed male rapper with clear flow, soft sung hook"),
    "trap": Genre(["trap music", "drill"], 142, "C# minor", ["dark"], ["synth bass", "synth", "drums"],
                  "modern melodic trap, half-time bounce, rolling hi-hats, deep 808s", "melodic male rap vocal, light autotune, ad-libs"),
    "drum and bass": Genre(["liquid drum and bass", "liquid dnb", "liquid", "drum & bass", "drum n bass", "dnb", "d&b"],
                           174, "F minor", ["dreamy"], ["synth pads", "piano", "synth bass", "drums"],
                           "liquid drum and bass, flowing rolling breakbeats, smooth deep sub, lush atmosphere, soulful and weightless",
                           "airy soulful female vocal with long reverb"),
    "heavy drum and bass": Genre(["neurofunk", "jump up", "jungle", "heavy dnb"], 174, "E minor", ["aggressive"],
                                 ["synth bass", "synth", "drums"],
                                 "heavy dancefloor drum and bass, hard-hitting breakbeats, growling bass drops", "commanding vocal hook, MC shouts"),
    "rock": Genre(["alt rock", "alternative rock", "radio rock", "surf rock"], 128, "E major", ["energetic"],
                  ["electric guitar", "bass", "drums"],
                  "anthemic modern radio rock, driving live band, quiet verses and a huge chorus", "powerful slightly raspy male lead vocal"),
    "indie rock": Genre(["indie", "indie pop"], 122, "A major", ["nostalgic"], ["electric guitar", "bass", "drums"],
                        "jangly indie rock, danceable live groove, warm and slightly rough", "conversational lead vocal, group backing vocals"),
    "pop punk": Genre(["punk"], 165, "A major", ["energetic"], ["electric guitar", "bass", "drums"],
                      "fast pop punk, shout-along chorus", "energetic youthful lead vocal, gang vocals"),
    "metal": Genre(["heavy metal", "commercial metal", "radio metal", "hard rock", "metalcore", "nu metal"], 138, "D minor", ["aggressive"],
                   ["electric guitar", "bass", "drums"],
                   "polished commercial metal, heavy palm-muted riffs, pounding double kick, soaring melodic chorus",
                   "powerful melodic male vocal, gritty shouts in the verses"),
    "edm": Genre(["electronic", "dance music", "future bass", "big room", "trance"], 126, "G minor", ["energetic"], ["synth", "synth bass", "drums"],
                 "festival dance anthem, rising build-ups, euphoric melodic drop", "emotive female vocal, chopped vocal hook"),
    "deep house": Genre(["house"], 124, "A minor", ["warm"], ["drums", "synth bass", "organ"],
                        "deep house, four on the floor, night club groove", "soulful smooth vocal"),
    "techno": Genre([], 132, "F minor", ["dark"], ["drums", "synth bass", "synth"],
                    "driving warehouse techno, hypnotic pulse", "sparse whispered vocal phrases"),
    "uk garage": Genre(["garage", "2-step", "two step"], 132, "G minor", ["smooth"], ["synth bass", "electric piano", "drums"],
                       "UK garage, shuffling swung two-step beat, late night city feel", "silky R&B vocal, chopped vocal samples"),
    "synthwave": Genre(["retrowave", "outrun"], 100, "C minor", ["nostalgic"], ["synth", "synth bass", "drums"],
                       "1980s synthwave, gated reverb, neon night drive", "wistful lead vocal with wide reverb"),
    "funk": Genre(["funky"], 108, "E minor", ["energetic"], ["bass", "electric guitar", "drums", "horns", "clavinet"],
                  "1970s funk, tight dry pocket groove", "charismatic soulful lead vocal, call and response backing vocals"),
    "disco": Genre(["nu disco"], 118, "C minor", ["happy"], ["bass", "drums", "strings", "electric guitar"],
                   "glittering disco, four on the floor, dance floor groove", "joyful diva vocal, group harmonies"),
    "r&b": Genre(["rnb", "r and b", "slow jam"], 84, "D minor", ["smooth"], ["electric piano", "bass", "drums"],
                 "smooth modern R&B, slow late night groove", "soulful intimate lead vocal, layered harmonies"),
    "soul": Genre(["motown"], 96, "A minor", ["warm"], ["organ", "bass", "drums", "horns"],
                  "classic soul, live room warmth", "big gospel-tinged lead vocal"),
    "afrobeats": Genre(["afrobeat", "afro pop", "afropop", "amapiano"], 104, "F# minor", ["happy"], ["percussion", "synth bass", "electric guitar", "drums"],
                       "sunny afrobeats, syncopated bouncing rhythm, summer party", "relaxed melodic male vocal, group responses"),
    "reggaeton": Genre(["latin pop", "latin", "dembow"], 94, "B minor", ["energetic"], ["synth bass", "synth", "percussion", "drums"],
                       "reggaeton, dembow rhythm, hot night club", "confident melodic lead vocal"),
    "reggae": Genre(["dub"], 76, "A minor", ["relaxed"], ["electric guitar", "bass", "drums", "organ"],
                    "roots reggae, offbeat skank, sunny", "easy-going lead vocal, warm harmonies"),
    "country": Genre([], 90, "G major", ["warm"], ["acoustic guitar", "pedal steel", "bass", "drums"],
                     "modern radio country, storytelling", "heartfelt lead vocal with a slight twang"),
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
    "tuba": [],
}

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
    "warm": ["warmer", "cozy", "cosy"],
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


def family(name: str) -> set[str]:
    return {name, *FAMILIES.get(name, [])}
