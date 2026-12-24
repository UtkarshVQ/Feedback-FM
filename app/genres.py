"""Starting points for each genre. Edit freely: used when a listener switches genre."""

# name: (other names people use, bpm, key, moods, instruments)
GENRES = {
    "lo-fi hip hop": (["lofi", "lo-fi", "lo fi", "study beats"], 78, "F major", ["relaxed"], ["electric piano", "drums", "upright bass"]),
    "funk": (["funky"], 108, "E minor", ["energetic"], ["bass", "electric guitar", "drums", "horns", "clavinet"]),
    "ambient": ([], 60, "D major", ["calm"], ["synth pads", "piano"]),
    "deep house": (["house"], 124, "A minor", ["warm"], ["drums", "synth bass", "organ"]),
    "techno": ([], 132, "F minor", ["dark"], ["drums", "synth bass", "synth"]),
    "jazz": (["jazzy", "bebop"], 132, "Bb major", ["warm"], ["piano", "upright bass", "drums"]),
    "bossa nova": (["bossa"], 125, "D minor", ["relaxed"], ["acoustic guitar", "percussion", "piano"]),
    "synthwave": (["retrowave", "outrun"], 100, "C minor", ["nostalgic"], ["synth", "synth bass", "drums"]),
    "acoustic folk": (["folk"], 92, "G major", ["warm"], ["acoustic guitar"]),
    "drum and bass": (["drum & bass", "drum n bass", "dnb", "d&b"], 174, "F minor", ["energetic"], ["drums", "synth bass", "synth pads"]),
    "rock": (["surf rock"], 140, "E major", ["energetic"], ["electric guitar", "bass", "drums"]),
    "pop punk": (["punk"], 165, "A major", ["energetic"], ["electric guitar", "bass", "drums"]),
    "metal": (["heavy metal"], 150, "E minor", ["aggressive"], ["electric guitar", "bass", "drums"]),
    "cinematic orchestral": (["cinematic", "orchestral", "film score", "classical"], 72, "C minor", ["dramatic"], ["strings", "brass", "timpani"]),
    "r&b": (["rnb", "r and b", "slow jam"], 84, "D minor", ["smooth"], ["electric piano", "bass", "drums"]),
    "soul": (["motown"], 96, "A minor", ["warm"], ["organ", "bass", "drums", "horns"]),
    "country": ([], 90, "G major", ["warm"], ["acoustic guitar", "pedal steel", "bass", "drums"]),
    "reggae": (["dub"], 76, "A minor", ["relaxed"], ["electric guitar", "bass", "drums", "organ"]),
    "disco": ([], 118, "C minor", ["happy"], ["bass", "drums", "strings", "electric guitar"]),
    "blues": ([], 80, "E minor", ["sad"], ["electric guitar", "bass", "drums", "organ"]),
    "pop": ([], 116, "C major", ["happy"], ["synth", "bass", "drums"]),
    "polka": ([], 140, "C major", ["playful"], ["accordion", "tuba", "drums"]),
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
