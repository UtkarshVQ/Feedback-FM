"""Start ACE-Step's REST API with low-memory settings.

Run this with ACE-Step's own Python, never the radio app's:

    <ACE-Step-1.5>/.venv/Scripts/python music_server/launch.py

It leaves the ACE-Step checkout untouched and adjusts six things at runtime:

1. INT8. Their GUI turns INT8 on for 8GB cards, but their REST server has no
   setting for it, so we pass it in here.
2. The 1.7B LM and the turbo model. Their startup check downloads them even when
   they are not used. We drop them from the required list (saves 8GB of disk).
3. The LM only runs for songs that ask for it (thinking=true).
4. /radio/vram, a small endpoint that reports peak GPU memory.
5. /radio/song, which says when each line of a finished song is sung (ACE-Step can
   work this out, but only their GUI uses it), how loud the singing is throughout, and
   where to find the band without the singer.
6. /radio/heard, which listens to a finished song for one instrument. /radio/song also says
   when each instrument can be heard, for the picture on the page.
"""

import argparse
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACESTEP_HOME = Path(os.environ.get("ACESTEP_HOME", ROOT.parent / "ACE-Step-1.5"))

parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=["lm", "dit"], default="dit",
                    help="dit = the music model only. lm = also load the 0.6B planner, for songs that ask for it")
parser.add_argument("--port", type=int, default=8001)
parser.add_argument("--quant", choices=["int8", "none"], default="int8")
parser.add_argument("--dit-offload", choices=["on", "off"], default="off",
                    help="move the DiT to system RAM between songs. Saves about 1GB of VRAM but leaks "
                         "3-7GB of system memory per song (see docs/STEP0.md), so leave it off")
parser.add_argument("--model", choices=["acestep-v15-turbo", "acestep-v15-sft"], default="acestep-v15-sft",
                    help="sft sings clearly and follows the description without the planner. turbo needs it")
args = parser.parse_args()

os.environ.update({
    "ACESTEP_PROJECT_ROOT": str(ACESTEP_HOME),
    "ACESTEP_CONFIG_PATH": args.model,
    "ACESTEP_INIT_LLM": "true" if args.mode == "lm" else "false",
    "ACESTEP_LM_MODEL_PATH": "acestep-5Hz-lm-0.6B",
    "ACESTEP_LM_BACKEND": "pt",
    "ACESTEP_OFFLOAD_TO_CPU": "true",
    "ACESTEP_LM_OFFLOAD_TO_CPU": "true",
    "ACESTEP_OFFLOAD_DIT_TO_CPU": "true" if args.dit_offload == "on" else "false",
    "ACESTEP_NO_INIT": "false",        # load at startup, not on the first song
    "ACESTEP_QUEUE_WORKERS": "1",      # one GPU job at a time
    "ACESTEP_API_WORKERS": "1",
    "ACESTEP_DOWNLOAD_SOURCE": "huggingface",
})
os.chdir(ACESTEP_HOME)
sys.path.insert(0, str(ACESTEP_HOME))

import torch  # noqa: E402
import uvicorn  # noqa: E402
from acestep import model_downloader  # noqa: E402
from acestep.handler import AceStepHandler  # noqa: E402

for unused in {"acestep-5Hz-lm-1.7B", "acestep-v15-turbo"} - {args.model}:
    if unused in model_downloader.MAIN_MODEL_COMPONENTS:
        model_downloader.MAIN_MODEL_COMPONENTS.remove(unused)

if args.quant == "int8":
    _original_init = AceStepHandler.initialize_service

    def _init_with_int8(self, *a, **kw):
        kw.setdefault("quantization", "int8_weight_only")
        return _original_init(self, *a, **kw)

    AceStepHandler.initialize_service = _init_with_int8

import listen  # noqa: E402
from vocals import separate  # noqa: E402
from acestep.api_server import app  # noqa: E402
from acestep.api import job_blocking_generation  # noqa: E402

# With the LM loaded, their server also runs it for thinking=False songs, just to
# fill in missing details. We always send those details, so skip it: this is what
# lets one server make fast DiT-only instrumentals and LM-planned vocal songs.
_original_setup = job_blocking_generation.build_generation_setup


def _setup_without_lm(**kw):
    setup = _original_setup(**kw)
    if not setup.params.thinking:
        setup.params.use_cot_metas = False
    return setup


job_blocking_generation.build_generation_setup = _setup_without_lm

# Taken straight after each song, while its data is still in memory
_song_details = {}
_original_response = job_blocking_generation.build_generation_success_response


def band_file(path: str) -> str:
    """Where the version without the singer is kept."""
    return str(Path(path).with_suffix(".band.flac"))


def _lyric_lines(x: dict) -> list[dict]:
    r = app.state.handler.get_lyric_timestamp(
        pred_latent=x["pred_latents"][:1], encoder_hidden_states=x["encoder_hidden_states"][:1],
        encoder_attention_mask=x["encoder_attention_mask"][:1], context_latents=x["context_latents"][:1],
        lyric_token_ids=x["lyric_token_idss"][:1], total_duration_seconds=x["pred_latents"].shape[1] / 25.0)
    if r.get("error"):
        raise RuntimeError(r["error"])
    return [{"text": s.text, "start": s.start, "end": s.end} for s in r["sentence_timestamps"]]


def _response_with_details(*, result, params, **kw):
    out = _original_response(result=result, params=params, **kw)
    for path in (out.get("raw_audio_paths") or [])[:1]:
        start, details, errors = time.time(), {"lines": []}, []
        # These are extras: never lose a finished song over them
        sung = "[instrumental]" != (params.lyrics or "").strip().lower()
        if sung:
            try:
                details["lines"] = _lyric_lines(result.extra_outputs)
            except Exception as e:
                errors.append(f"lyrics: {e}")
        try:
            details.update(separate(path, band_file(path)))
            details["band"] = band_file(path)
            details["parts"] = listen.parts(band_file(path))
        except Exception as e:
            errors.append(f"vocals: {e}")
        _song_details[path] = {**details, "error": "; ".join(errors) or None, "took_s": round(time.time() - start, 2)}
        while len(_song_details) > 20:
            _song_details.pop(next(iter(_song_details)))
    return out


job_blocking_generation.build_generation_success_response = _response_with_details


def song_details(path: str) -> dict:
    return _song_details.get(path, {"lines": [], "error": "no details for this song"})


def _is_ours(path: str) -> bool:
    return Path(app.state.temp_audio_dir).resolve() in Path(path).resolve().parents and Path(path).suffix in (".flac", ".wav", ".mp3")


def song_heard(path: str, instrument: str) -> dict:
    """How clearly an instrument can be heard, 0 to 1, or null if we can't tell."""
    band = Path(band_file(path))
    return {"heard": listen.heard(str(band if band.exists() else path), instrument) if _is_ours(path) else None}


def forget_song(path: str) -> dict:
    """Delete a song the radio has copied. Their server would keep every song forever."""
    if _is_ours(path):
        Path(path).unlink(missing_ok=True)
        Path(band_file(path)).unlink(missing_ok=True)
        _song_details.pop(path, None)
        return {"deleted": True}
    return {"deleted": False}


def vram(reset: bool = False) -> dict:
    """Peak GPU memory since the last reset, as PyTorch sees it."""
    handler = app.state.handler
    out = {
        "pid": os.getpid(),
        "peak_allocated_mb": torch.cuda.max_memory_allocated() / 2**20,
        "peak_reserved_mb": torch.cuda.max_memory_reserved() / 2**20,
        "quantization": getattr(handler, "quantization", None),
        "llm_ready": bool(getattr(app.state, "_llm_initialized", False)),
    }
    if reset:
        torch.cuda.reset_peak_memory_stats()
    return out


app.add_api_route("/radio/vram", vram, methods=["GET"])
app.add_api_route("/radio/song", song_details, methods=["GET"])
app.add_api_route("/radio/song", forget_song, methods=["DELETE"])
app.add_api_route("/radio/heard", song_heard, methods=["GET"])

if __name__ == "__main__":
    threading.Thread(target=listen.fetch, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, workers=1)
