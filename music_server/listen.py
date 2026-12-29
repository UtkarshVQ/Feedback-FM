"""Listens to a finished song for one instrument, because the music model leaves out about half of those it is asked for.

Uses MIT's Audio Spectrogram Transformer (free, BSD licence, about 350MB, downloaded once into models/listener).
It knows AudioSet's 527 everyday sounds. Needs PyTorch, so it runs with ACE-Step's Python.
"""

import os
from pathlib import Path

import soundfile as sf
import torch
import torchaudio

MODEL = "MIT/ast-finetuned-audioset-10-10-0.4593"
HOME = Path(os.environ.get("LISTENER_HOME") or Path(__file__).resolve().parent.parent / "models" / "listener")
RATE, WINDOW_S, PART_S = 16000, 10, 5

# Our word for it: AudioSet's words. Instruments it can't tell apart from others are left out, and never checked
SOUNDS = {
    "accordion": ["Accordion"], "banjo": ["Banjo"], "flute": ["Flute"], "harmonica": ["Harmonica"], "saxophone": ["Saxophone"],
    "trumpet": ["Trumpet"], "horns": ["Brass instrument", "Trumpet", "Trombone"], "brass": ["Brass instrument", "Trumpet", "Trombone"],
    "strings": ["Violin, fiddle", "Bowed string instrument", "String section", "Cello"], "pedal steel": ["Steel guitar, slide guitar"],
    "organ": ["Organ", "Hammond organ", "Electronic organ"], "electric piano": ["Electric piano"], "upright bass": ["Double bass"],
}
# Good enough for the picture on the page, but too vague to judge a song by
ALL_SOUNDS = {
    **SOUNDS, "drums": ["Drum kit", "Drum", "Snare drum", "Bass drum", "Drum machine", "Drum roll"], "percussion": ["Percussion", "Tabla", "Shaker", "Tambourine", "Cowbell"],
    "bass": ["Bass guitar"], "electric guitar": ["Electric guitar", "Distortion", "Tapping (guitar technique)"], "acoustic guitar": ["Acoustic guitar", "Strum"], "piano": ["Piano", "Keyboard (musical)"],
    "synth": ["Synthesizer", "Sampler", "Theremin"],
    # What a listener may add to the mixer (assets/styles.json). Those AudioSet has no word for are left out
    "violin": ["Violin, fiddle"], "fiddle": ["Violin, fiddle"], "cello": ["Cello"], "harp": ["Harp"], "sitar": ["Sitar"],
    "mandolin": ["Mandolin"], "ukulele": ["Ukulele"], "marimba": ["Marimba, xylophone"], "vibraphone": ["Vibraphone"], "steel pan": ["Steelpan"],
    "tabla": ["Tabla"], "choir": ["Choir", "Chant"], "koto": ["Zither"], "guzheng": ["Zither"], "qanun": ["Zither"],
    "bansuri": ["Flute"], "ney": ["Flute"], "dizi": ["Flute"], "shakuhachi": ["Flute"], "beatbox": ["Beatboxing"],
    "spanish guitar": ["Acoustic guitar", "Strum"], "taiko": ["Drum", "Timpani", "Bass drum"], "gamelan": ["Gong", "Mallet percussion"],
}
_extractor = _model = None


def ready() -> bool:
    return (HOME / "config.json").exists()


def fetch() -> None:
    """Download it, unless it's already here."""
    if not ready():
        from huggingface_hub import snapshot_download
        snapshot_download(MODEL, local_dir=HOME, allow_patterns=["*.json", "model.safetensors"])


def _listen(windows: list, cpu: bool = False) -> torch.Tensor:
    """What it hears in each stretch of 16kHz sound: a row of 527 scores for each."""
    global _extractor, _model
    if _model is None:
        from transformers import ASTFeatureExtractor, ASTForAudioClassification
        _extractor = ASTFeatureExtractor.from_pretrained(HOME)
        _model = ASTForAudioClassification.from_pretrained(HOME).eval()
    device = "cuda" if torch.cuda.is_available() and not cpu else "cpu"
    try:
        _model.to(device)
        with torch.inference_mode():
            return torch.cat([torch.sigmoid(_model(**_extractor([w], sampling_rate=RATE, return_tensors="pt").to(device)).logits).cpu() for w in windows])
    finally:
        _model.to("cpu")
        if device == "cuda":
            torch.cuda.empty_cache()


def _read(path: str):
    audio, rate = sf.read(path, always_2d=True, dtype="float32")
    return torchaudio.functional.resample(torch.from_numpy(audio.mean(1)), rate, RATE).numpy()


def _score(seen: torch.Tensor, instrument: str) -> torch.Tensor:
    names = {v: k for k, v in _model.config.id2label.items()}
    return seen[:, [names[s] for s in ALL_SOUNDS[instrument] if s in names]].max(1).values


def heard(path: str, instrument: str) -> float | None:
    """How clearly the instrument can be heard over the whole song, 0 to 1. None if this can't tell."""
    if instrument not in SOUNDS or not ready():
        return None
    x, size = _read(path), WINDOW_S * RATE
    seen = _listen([x[i:i + size] for i in range(0, max(1, len(x) - size // 2), size)])
    return round(float(_score(seen.mean(0, keepdim=True), instrument)[0]), 4)


def parts(path: str, cpu: bool = False) -> dict[str, list[float]]:
    """How clearly each instrument can be heard as the song goes on, every PART_S seconds. For the picture behind the lyrics."""
    if not ready():
        return {}
    x, step = _read(path), PART_S * RATE
    seen = _listen([x[max(0, i - step // 2): i + step + step // 2] for i in range(0, max(1, len(x) - step // 2), step)], cpu)
    out = {name: [round(float(v), 3) for v in _score(seen, name)] for name in ALL_SOUNDS}
    return {name: levels for name, levels in out.items() if max(levels) >= 0.01}
