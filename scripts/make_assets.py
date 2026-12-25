"""Build the saved audio in assets/: tuning static and fallback tracks.

    .venv/Scripts/python scripts/make_assets.py

Fallback tracks are the best ACE-Step clips so far, trimmed and saved as
MP3. If those clips aren't on this machine, the existing ones are kept.
"""

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.analysis import LyricLine, analyse  # noqa: E402
from app.audio import RATE, fade, normalise_peak, soften, trim_end_silence, write  # noqa: E402

ASSETS = ROOT / "assets"
CLIPS = ROOT / "step0" / "output"

# (clip in step0/output/songs, title, genre, bpm, key, instruments, vocals)
FALLBACKS = [
    ("lofi", "Dust on the Needle", "lo-fi hip hop", 78, "F major", ["electric piano", "drums", "upright bass"], False),
    ("funk", "Loose Change", "funk", 108, "E minor", ["bass", "electric guitar", "drums", "horns", "clavinet"], False),
    ("house", "Basement Weather", "deep house", 124, "A minor", ["drums", "synth bass", "organ"], False),
    ("jazz_trio", "Third Table From the Back", "jazz", 132, "Bb major", ["piano", "upright bass", "drums"], False),
    ("synthwave", "Chrome Sunset", "synthwave", 100, "C minor", ["synth", "synth bass", "drums"], False),
    ("rock_instrumental", "Salt and Reverb", "rock", 140, "E major", ["electric guitar", "bass", "drums"], False),
    ("cinematic", "The Long Hallway", "cinematic orchestral", 72, "C minor", ["strings", "brass", "timpani"], False),
    ("leftovers", "Who Ate My Leftovers", "r&b", 84, "D minor", ["electric piano", "bass", "percussion"], True),
    ("pop_short", "Turn It Up for Me", "pop", 116, "C major", ["synth", "bass", "drums"], True),
    ("chill_rap", "Slow Elevator", "chill rap", 86, "D minor", ["electric piano", "bass", "drums"], True),
    ("dnb_a", "Carry Me Over", "drum and bass", 174, "F minor", ["synth pads", "piano", "synth bass", "drums"], True),
    ("dnb_b", "Carry Me Over (Late Mix)", "drum and bass", 174, "F minor", ["synth pads", "electric piano", "synth bass", "drums"], True),
    ("rock", "Last Exit Open", "rock", 128, "E major", ["electric guitar", "bass", "drums"], True),
    ("metal", "Teeth of the Storm", "metal", 138, "D minor", ["electric guitar", "bass", "drums"], True),
    ("afrobeats", "Sun on My Side", "afrobeats", 104, "F# minor", ["percussion", "synth bass", "electric guitar", "drums"], True),
]


def make_static():
    """Tuning noise: hiss, crackle and a whistle that slides as the dial turns."""
    rng, n = np.random.default_rng(7), int(2.5 * RATE)
    t = np.arange(n) / RATE
    hiss = np.convolve(rng.standard_normal(n), np.ones(4) / 4, "same") * (0.5 + 0.3 * np.sin(2 * np.pi * 0.9 * t))
    crackle = (rng.random(n) > 0.9994) * rng.standard_normal(n) * 6
    whistle = 0.25 * np.sin(2 * np.pi * np.cumsum(900 + 700 * np.sin(2 * np.pi * 0.7 * t)) / RATE)
    write(ASSETS / "static.wav", fade(normalise_peak(hiss + crackle + whistle * (np.sin(2 * np.pi * 1.3 * t) > 0), 0.5), 0.05, 0.3))


def write_ogg(path: Path, audio: np.ndarray) -> None:
    """A little at a time: the encoder can't take a whole song at once."""
    with sf.SoundFile(path, "w", RATE, audio.shape[1], format="OGG", subtype="VORBIS", compression_level=0.6) as f:
        for i in range(0, len(audio), RATE):
            f.write(audio[i: i + RATE])


def make_fallbacks():
    tracks, analyses = [], {}
    for clip, title, genre, bpm, key, instruments, vocals in FALLBACKS:
        audio, rate = sf.read(CLIPS / "songs" / f"{clip}.flac", always_2d=True)
        assert rate == RATE
        before, strength = len(audio), 1.0 if "drum and bass" in genre else 0.3
        audio = soften(trim_end_silence(audio), strength)
        scale = 0.89 / np.abs(audio).max()
        audio = fade(audio * scale, 0.01, 0.2)
        file = f"fallback/{clip}.mp3"
        (ASSETS / "fallback").mkdir(parents=True, exist_ok=True)
        sf.write(ASSETS / file, audio, RATE, format="MP3", compression_level=0.35)
        # The band without its singer. To make these again, run music_server/vocals.py on the clip and save it as bands/<clip>.flac
        band_file, fresh = f"fallback/{clip}.band.ogg", CLIPS / "bands" / f"{clip}.flac"
        if fresh.exists():
            band, _ = sf.read(fresh, always_2d=True)
            band = soften(np.pad(band, ((0, max(0, before - len(band))), (0, 0)))[:len(audio)], strength)
            write_ogg(ASSETS / band_file, fade(band * scale, 0.01, 0.2))
        tracks.append(dict(file=file, band_file=band_file, title=title, seconds=round(len(audio) / RATE, 2), genre=genre, bpm=bpm, key=key,
                           instruments=instruments, vocals=vocals, comedy=clip == "leftovers"))
        timing = CLIPS / "songs" / f"{clip}.lyrics.json"
        data = json.loads(timing.read_text(encoding="utf-8")) if timing.exists() else {}
        analyses[file] = analyse(audio, bpm, vocals, [LyricLine(**x) for x in data.get("lines", [])], data.get("vocal_db")).model_dump()
        print(f"{file}: {len(audio) / RATE:.1f}s, {(ASSETS / file).stat().st_size / 1e6:.1f}MB")
    (ASSETS / "analysis.json").write_text(json.dumps(analyses), encoding="utf-8")
    return tracks


if __name__ == "__main__":
    manifest = ASSETS / "library.json"
    make_static()
    if (CLIPS / "songs").exists():
        fallbacks = make_fallbacks()
    else:
        print("Step 0 clips not found, keeping the existing fallback tracks")
        fallbacks = json.loads(manifest.read_text(encoding="utf-8"))["fallbacks"]
    manifest.write_text(json.dumps({"static": "static.wav", "fallbacks": fallbacks}, indent=1), encoding="utf-8")
