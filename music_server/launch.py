"""Start ACE-Step's REST API with low-memory settings.

Run this with ACE-Step's own Python, never the radio app's:

    <ACE-Step-1.5>/.venv/Scripts/python music_server/launch.py --mode lm

It leaves the ACE-Step checkout untouched and adjusts four things at runtime:

1. INT8. Their GUI turns INT8 on for 8GB cards, but their REST server has no
   setting for it, so we pass it in here.
2. The 1.7B LM. Their startup check downloads it even when it is not used.
   We drop it from the required list (saves 3.7GB of disk).
3. The LM only runs for songs that ask for it (thinking=true).
4. /radio/vram, a small endpoint that reports peak GPU memory.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACESTEP_HOME = Path(os.environ.get("ACESTEP_HOME", ROOT.parent / "ACE-Step-1.5"))

parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=["lm", "dit"], default="lm",
                    help="lm = 0.6B planner + DiT, dit = DiT only")
parser.add_argument("--port", type=int, default=8001)
parser.add_argument("--quant", choices=["int8", "none"], default="int8")
parser.add_argument("--dit-offload", choices=["on", "off"], default="off",
                    help="move the DiT to system RAM between songs. Saves about 1GB of VRAM but leaks "
                         "3-7GB of system memory per song (see step0/REPORT.md), so leave it off")
args = parser.parse_args()

os.environ.update({
    "ACESTEP_PROJECT_ROOT": str(ACESTEP_HOME),
    "ACESTEP_CONFIG_PATH": "acestep-v15-turbo",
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

if "acestep-5Hz-lm-1.7B" in model_downloader.MAIN_MODEL_COMPONENTS:
    model_downloader.MAIN_MODEL_COMPONENTS.remove("acestep-5Hz-lm-1.7B")

if args.quant == "int8":
    _original_init = AceStepHandler.initialize_service

    def _init_with_int8(self, *a, **kw):
        kw.setdefault("quantization", "int8_weight_only")
        return _original_init(self, *a, **kw)

    AceStepHandler.initialize_service = _init_with_int8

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

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=args.port, workers=1)
