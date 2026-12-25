"""The RJs' own voices: Chatterbox Turbo, a free speech model that laughs, sighs and hesitates.

Runs on the CPU, so it never competes with the music for the graphics card. Needs the
files in models/chatterbox/, which scripts/get_models.py downloads. The voices in
assets/voices/ were designed from a description: they aren't copies of anybody.
"""

import re
import threading
import time
from pathlib import Path

import numpy as np

from .base import ProviderError

ROOT = Path(__file__).resolve().parent.parent.parent
MODELS, VOICES = ROOT / "models" / "chatterbox", ROOT / "assets" / "voices"
PARTS = {"embed": "embed_tokens_fp16", "think": "language_model_q4", "sound": "conditional_decoder_q4"}
LISTEN = "speech_encoder_fp16"  # only needed to make a new voice: scripts/hear_voices.py
FILES = [MODELS / "tokenizer.json", *(MODELS / "onnx" / f"{p}{x}" for p in PARTS.values() for x in (".onnx", ".onnx_data"))]
RATE = 24000
START, STOP, SILENCE = 6561, 6562, 4299
HEADS, HEAD_DIM = 16, 64
TEMPERATURE, TOP_K, TOP_P, REPEAT_PENALTY = 0.8, 1000, 0.95, 1.2
TOKENS_A_SECOND = 25
SAMPLE = 6 * TOKENS_A_SECOND
SOUNDS = {"laugh", "chuckle", "sigh", "gasp", "cough", "sniff", "groan", "clear throat", "shush"}


def session(name: str, threads: int = 6, spin: bool = False):
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.add_session_config_entry("session.intra_op.allow_spinning", str(int(spin)))
    return onnxruntime.InferenceSession(str(MODELS / "onnx" / f"{name}.onnx"), options, providers=["CPUExecutionProvider"])


def learn_voice(audio: np.ndarray) -> dict[str, np.ndarray]:
    """Boil a recording (about ten seconds, 24kHz) down to what the model needs to speak like it."""
    names = ("cond_emb", "prompt_token", "speaker_embeddings", "speaker_features")
    v = dict(zip(names, session(LISTEN).run(None, {"audio_values": audio[None].astype(np.float32)})))
    # Every sentence is spoken with the sample in front of it, so a shorter sample is a quicker voice
    v["prompt_token"], v["speaker_features"] = v["prompt_token"][:, :SAMPLE], v["speaker_features"][:, :2 * SAMPLE]
    return v


class Chatterbox:
    def __init__(self):
        self._parts, self._voices, self._lock, self._urgent = None, {}, threading.Lock(), 0

    @staticmethod
    def available() -> bool:
        return all(f.exists() for f in FILES)

    def load(self) -> None:
        with self._lock:
            self._load()

    def _load(self) -> dict:
        if self._parts is None:
            if not self.available():
                raise ProviderError("the voice files are missing: run scripts/get_models.py")
            from tokenizers import Tokenizer
            self._tokens = Tokenizer.from_file(str(FILES[0]))
            self._parts = {"embed": session(PARTS["embed"], 1), "think": session(PARTS["think"], 6, spin=True), "sound": session(PARTS["sound"], 8, spin=True)}
        return self._parts

    def _voice(self, name: str) -> dict[str, np.ndarray]:
        if name not in self._voices:
            with np.load(VOICES / f"{name}.npz") as f:
                self._voices[name] = {k: f[k] for k in f.files}
        return self._voices[name]

    def render(self, text: str, voice: str | dict, seed: int | None = None, urgent: bool = True) -> np.ndarray:
        """Speech for a sentence or two. Longer texts are better in pieces.

        Something said now goes before something prepared for later: the later one waits, even mid-word."""
        with self._lock:
            parts, v = self._load(), voice if isinstance(voice, dict) else self._voice(voice)
            self._urgent += urgent
        try:
            return self._render(parts, text, v, np.random.default_rng(seed), urgent)
        finally:
            with self._lock:
                self._urgent -= urgent

    def _render(self, parts: dict, text: str, v: dict, rng: np.random.Generator, urgent: bool) -> np.ndarray:
        text = re.sub(r"\[([^\]]*)\]", lambda m: f"[{m[1].lower()}]" if m[1].lower() in SOUNDS else "", text).strip()
        limit = int(min(1000, (3 + len(text.split()) * 0.8) * TOKENS_A_SECOND))
        ids = np.array([self._tokens.encode(text).ids], dtype=np.int64)
        think = parts["think"]
        x = np.concatenate([v["cond_emb"], parts["embed"].run(None, {"input_ids": ids})[0]], axis=1).astype(np.float32)
        n = x.shape[1]
        past = {i.name: np.zeros((1, HEADS, 0, HEAD_DIM), np.float16 if "16" in i.type else np.float32) for i in think.get_inputs() if "past" in i.name}
        place, said = np.arange(n, dtype=np.int64)[None], [START]
        while len(said) <= limit:
            while self._urgent and not urgent:
                time.sleep(0.05)
            logits, *kept = think.run(None, {"inputs_embeds": x, "attention_mask": np.ones((1, n), np.int64), "position_ids": place, **past})
            token = _choose(logits[0, -1].astype(np.float64), said, rng)
            if token == STOP:
                break
            said.append(token)
            past = dict(zip(past, kept))
            n, place = n + 1, place[:, -1:] + 1
            x = parts["embed"].run(None, {"input_ids": np.array([[token]], np.int64)})[0].astype(np.float32)
        else:
            raise ProviderError("the voice got stuck")
        speech = np.concatenate([v["prompt_token"][0], [t for t in said[1:] if t < START], [SILENCE] * 3]).astype(np.int64)[None]
        return parts["sound"].run(None, {"speech_tokens": speech, "speaker_embeddings": v["speaker_embeddings"], "speaker_features": v["speaker_features"]})[0].squeeze()


def _choose(scores: np.ndarray, said: list[int], rng: np.random.Generator) -> int:
    before = np.unique(said)
    scores[before] = np.where(scores[before] < 0, scores[before] * REPEAT_PENALTY, scores[before] / REPEAT_PENALTY)
    top = np.argsort(scores)[::-1][:TOP_K]
    p = np.exp((scores[top] - scores[top[0]]) / TEMPERATURE)
    p /= p.sum()
    keep = max(1, int(np.searchsorted(np.cumsum(p), TOP_P)) + 1)
    return int(rng.choice(top[:keep], p=p[:keep] / p[:keep].sum()))
