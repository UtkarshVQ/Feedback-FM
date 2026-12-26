"""Listens to a finished song for one instrument, because the music model leaves out about half of those it is asked for.

Uses MIT's Audio Spectrogram Transformer (free, BSD licence, about 350MB, downloaded once into models/listener).
It knows AudioSet's 527 everyday sounds. Needs PyTorch, so it runs with ACE-Step's Python.
"""

from pathlib import Path

import soundfile as sf
import torch
import torchaudio

MODEL = "MIT/ast-finetuned-audioset-10-10-0.4593"
HOME = Path(__file__).resolve().parent.parent / "models" / "listener"
RATE, WINDOW_S = 16000, 10

# Our word for it: AudioSet's words. Instruments it can't tell apart from others are left out, and never checked
SOUNDS = {
    "accordion": ["Accordion"], "banjo": ["Banjo"], "flute": ["Flute"], "harmonica": ["Harmonica"], "saxophone": ["Saxophone"],
    "trumpet": ["Trumpet"], "horns": ["Brass instrument", "Trumpet", "Trombone"], "brass": ["Brass instrument", "Trumpet", "Trombone"],
    "strings": ["Violin, fiddle", "Bowed string instrument", "String section", "Cello"], "pedal steel": ["Steel guitar, slide guitar"],
    "organ": ["Organ", "Hammond organ", "Electronic organ"], "electric piano": ["Electric piano"], "upright bass": ["Double bass"],
}
_extractor = _model = None


def ready() -> bool:
    return (HOME / "config.json").exists()


def fetch() -> None:
    """Download it, unless it's already here."""
    if not ready():
        from huggingface_hub import snapshot_download
        snapshot_download(MODEL, local_dir=HOME, allow_patterns=["*.json", "model.safetensors"])


def heard(path: str, instrument: str) -> float | None:
    """How clearly the instrument can be heard over the whole song, 0 to 1. None if this can't tell."""
    global _extractor, _model
    if instrument not in SOUNDS or not ready():
        return None
    if _model is None:
        from transformers import ASTFeatureExtractor, ASTForAudioClassification
        _extractor = ASTFeatureExtractor.from_pretrained(HOME)
        _model = ASTForAudioClassification.from_pretrained(HOME).eval()
    audio, rate = sf.read(path, always_2d=True, dtype="float32")
    x = torchaudio.functional.resample(torch.from_numpy(audio.mean(1)), rate, RATE).numpy()
    size = WINDOW_S * RATE
    windows = [x[i:i + size] for i in range(0, max(1, len(x) - size // 2), size)]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    names = {v: k for k, v in _model.config.id2label.items()}
    try:
        _model.to(device)
        with torch.inference_mode():
            seen = torch.cat([torch.sigmoid(_model(**_extractor([w], sampling_rate=RATE, return_tensors="pt").to(device)).logits) for w in windows]).mean(0)
    finally:
        _model.to("cpu")
        if device == "cuda":
            torch.cuda.empty_cache()
    return round(max(float(seen[names[s]]) for s in SOUNDS[instrument] if s in names), 4)
