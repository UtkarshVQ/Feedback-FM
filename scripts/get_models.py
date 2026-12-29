"""Download everything the radio needs, about 7GB. Free, and only needed once. Run it again if it was interrupted.

    .venv/Scripts/python scripts/get_models.py

Every file is checked against the fingerprint of the one this project was made with. One that differs is thrown away, not run.
"""
import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import unmix  # noqa: E402
from app.ears import MODELS, Ears  # noqa: E402
from app.providers.kokoro import FILES  # noqa: E402

SIZE = "the music engine, the music model and backup voices, about 7GB (the README says where they come from)"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
# acestep.cpp has no releases on GitHub. This is its author's own ready-made Windows version, linked from its README
ENGINE = "https://www.serveurperso.com/temp/acestep.cpp-win64/build/Release/"
ENGINE_FILES = {
    "ace-server.exe": "823b7443f01318dde93d8378878a213cfb57908b2354c580bc4797e093656c2b",
    "ggml-base.dll": "5e9307e72737e28961ee658c35a3d37e45d181da26f605495dece05b5db9d3d7",
    "ggml-cpu-alderlake.dll": "0c05e8d0d7224f7eb23c9491dd26a507a1545beabeb59f4182e57c2bcf9f95aa",
    "ggml-cpu-haswell.dll": "ffbe622b33e2a84721e204df43bffd45a1830426911ea9f2d11f5bcd78df188e",
    "ggml-cpu-icelake.dll": "20d83d152b70d684eb9942a9e450b66d7e5b261d88ff6189b7315e2ce307f501",
    "ggml-cpu-sandybridge.dll": "e45668747ba9f6c8388adb8178f4223088d1df675aabbe11dd49c73d7a60f556",
    "ggml-cpu-skylakex.dll": "811ae36f619b0fd40bf1d8ccc315efa3a0042643b2f9c8d5298abc0357845caf",
    "ggml-cpu-sse42.dll": "beafc6a8aae9e5120d755d17259a4245fde16a457d9d9a0d876d5a21f488db6b",
    "ggml-cpu-x64.dll": "bb5d88f8af148cd63771c9fd9511e3aa4048d9f93222ff2427f21a19b84f50d6",
    "ggml-cuda.dll": "f2a5ae8690bfca397cfe279e21cc33d89acc3f39ef704a095fd0d967db3caf7b",
    "ggml.dll": "53270835b2c3fded44a3ee468953fce77e9abcecbeacdb29b44210fafd71178c",
}
# NVIDIA's own maths library, from the Python package index. Without it the engine says nothing and uses the processor, which is far too slow
CUDA = "https://files.pythonhosted.org/packages/a9/c8/1cffcc871945b15f841dc38b0667cc9c47581e355765f6a334e5718bdf5f/nvidia_cublas-13.11.0.59-py3-none-win_amd64.whl"
CUDA_WHEEL = "d588500dea1bbb55139862456cfb9d869c984ffd408a28f04351a47f19eec3b0"
CUDA_FILES = ("cublas64_13.dll", "cublasLt64_13.dll")
MUSIC = "Serveurperso/ACE-Step-1.5-GGUF"
MUSIC_FILES = {
    "acestep-v15-sft-Q5_K_M.gguf": "ad8fd75d58c53b3e6a6b23c2660df8f65d96603118a2a5e3c67a744c470efb82",
    "acestep-v15-sftturbo50-Q8_0.gguf": "3fab14cf0d8efa249edf49b6fd0392bac54f1a80514567a5ae4164853339ecb3",
    "Qwen3-Embedding-0.6B-Q8_0.gguf": "972f23255e46adfe744a0eb9a0039f3c63988f65753b0968d776e8b27168c321",
    "vae-BF16.gguf": "0599862ac5d15cd308e1d2e368373aea6c02e25ebd1737ad4a4562a0901b0ef8",
}
SINGER = "f4f365207c56deb115bceedff3ad8fe98a751c745f9e370cecec6226b8b47184"


def fingerprint(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check(path: Path, expected: str) -> None:
    if fingerprint(path) != expected:
        path.unlink()
        sys.exit(f"{path.name} isn't the file this project was made with, so it was thrown away. Try again, or see the README.")


def fetch(url: str, path: Path, expected: str | None = None) -> None:
    if path.exists():
        return
    print("Downloading", path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    urllib.request.urlretrieve(url, part)
    if expected:
        check(part, expected)
    part.replace(path)


def fetch_cuda(folder: Path) -> None:
    if all((folder / name).exists() for name in CUDA_FILES):
        return
    wheel = folder / "cublas.whl"
    fetch(CUDA, wheel, CUDA_WHEEL)
    with zipfile.ZipFile(wheel) as z:
        for name in CUDA_FILES:
            part = folder / (name + ".part")
            with z.open(f"nvidia/cu13/bin/x86_64/{name}") as a, open(part, "wb") as b:
                shutil.copyfileobj(a, b)
            part.replace(folder / name)
    wheel.unlink()


def fetch_music(folder: Path) -> None:
    from huggingface_hub import hf_hub_download
    for name, expected in MUSIC_FILES.items():
        if not (folder / name).exists():
            print("Downloading", name)
            hf_hub_download(MUSIC, name, local_dir=folder)
            check(folder / name, expected)


def missing() -> bool:
    files = [ROOT / "engine" / name for name in (*ENGINE_FILES, *CUDA_FILES)] + [ROOT / "models" / "music" / name for name in MUSIC_FILES] + [unmix.MODEL, *FILES]
    return not all(f.exists() for f in files) or not any(MODELS.glob("models--*whisper*/snapshots/*/model.bin"))


def get() -> None:
    for name, expected in ENGINE_FILES.items():
        fetch(ENGINE + name, ROOT / "engine" / name, expected)
    fetch_cuda(ROOT / "engine")
    fetch_music(ROOT / "models" / "music")
    fetch(unmix.SOURCE, unmix.MODEL, SINGER)
    for path in FILES:
        fetch(KOKORO + path.name, path)
    print("Downloading the listening model if it isn't here yet")
    Ears().load()
    print("Ready")


if __name__ == "__main__":
    get()
