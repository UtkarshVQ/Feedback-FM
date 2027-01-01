"""Make the app and its installer. Everything ends up in build/.

    uv sync --group app
    .venv/Scripts/python desktop/build.py                 # build/<name>-Setup-<version>.exe
    .venv/Scripts/python desktop/build.py --no-installer  # only the folder with the app in it

The installer is made with NSIS (free, https://nsis.sourceforge.io), which is downloaded into build/ the first time.
"""
import argparse
import hashlib
import importlib.metadata as meta
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import product  # noqa: E402
from desktop import SLUG  # noqa: E402

BUILD = ROOT / "build"
NSIS, NSIS_SHA256 = "3.11", "c7d27f780ddb6cffb4730138cd1591e841f4b7edb155856901cdf5f214394fa1"
NSIS_URL = f"https://downloads.sourceforge.net/project/nsis/NSIS%203/{NSIS}/nsis-{NSIS}.zip"
ONLY_FOR_US = {"pytest", "pytest-asyncio", "pytest-xdist", "execnet", "iniconfig", "pluggy", "pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile", "pywin32-ctypes", "setuptools", "av", "pygments"}
# PyAV brings a video library that is partly GPL, and Whisper only needs it to open files, which we never ask it to: see app/ears.py
LEFT_OUT = ["av", "pytest", "_pytest", "tkinter", "matplotlib", "IPython", "pandas", "torch", "PyQt5", "PyQt6", "PySide6", "setuptools"]
NOT_SHIPPED = ("pedalboard", "phonemizer", "espeakng", "avcodec", "x264", "x265")  # GPL: the app must stay free of these


def notices() -> str:
    """The licences of everything that is inside the app."""
    out = [f"{product.NAME} {product.VERSION}\n\n{(ROOT / 'LICENSE').read_text(encoding='utf-8')}", (ROOT / "desktop" / "MODELS.txt").read_text(encoding="utf-8")]
    for d in sorted(meta.distributions(), key=lambda d: d.name.lower()):
        if d.name.lower().replace("_", "-") in ONLY_FOR_US:
            continue
        kind = d.metadata.get("License-Expression") or next((c.split("::")[-1].strip() for c in d.metadata.get_all("Classifier", []) if c.startswith("License ::")), "") or (d.metadata.get("License") or "see below").splitlines()[0]
        texts = [f for f in d.files or [] if any(w in f.name.upper() for w in ("LICENSE", "LICENCE", "COPYING", "NOTICE")) and f.suffix.lower() in ("", ".txt", ".md", ".rst")]
        out.append(f"{d.name} {d.version}: {kind}\n\n" + "\n\n".join(t for f in texts if (t := Path(d.locate_file(f)).read_text(encoding="utf-8", errors="replace").strip())))
    out.append("Python 3\n\n" + (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8", errors="replace"))
    return ("\n\n" + "=" * 100 + "\n\n").join(out)


def freeze() -> Path:
    (BUILD / "THIRD-PARTY.txt").write_text(notices(), encoding="utf-8")
    numbers = (*map(int, product.VERSION.split(".")), 0)
    (BUILD / "version.txt").write_text(f"""VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}), kids=[StringFileInfo([StringTable('040904B0', [
        StringStruct('FileDescription', '{product.NAME}'), StringStruct('ProductName', '{product.NAME}'), StringStruct('FileVersion', '{product.VERSION}'), StringStruct('ProductVersion', '{product.VERSION}'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 Utkarsh Singh. MIT licence.')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])""", encoding="utf-8")
    inside = {"web": "web", "assets": "assets", "desktop/web": "desktop/web", "desktop/icon.ico": "desktop", "build/THIRD-PARTY.txt": ".", "music_server": "music_server", "engine": "engine", "discord-bot/art": "art"}
    args = ["--noconfirm", "--windowed", "--onedir", "--log-level", "WARN", "--name", SLUG, "--icon", str(ROOT / "desktop" / "icon.ico"), "--version-file", str(BUILD / "version.txt"),
            "--distpath", str(BUILD / "app"), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD / "work"), "--paths", str(ROOT), "--collect-submodules", "uvicorn", "--collect-data", "faster_whisper",
            "--paths", str(ROOT / "discord-bot"), "--hidden-import", "bot.client", "--collect-data", "discord", "--collect-binaries", "discord", "--collect-all", "davey"]
    shipped = BUILD / "engine"
    shutil.rmtree(shipped, ignore_errors=True)
    if (ROOT / "engine").exists():  # what the listener has to download from NVIDIA stays out
        shipped.mkdir()
        for f in product.SHIPPED:
            shutil.copy2(ROOT / "engine" / f, shipped / f)
    for source, to in inside.items():
        path = shipped if source == "engine" else ROOT / source
        if path.exists():
            args += ["--add-data", f"{path};{to}"]
    for f in (ROOT / "app").rglob("*"):  # word lists and the like, next to the code that reads them
        if f.is_file() and f.suffix not in (".py", ".pyc"):
            args += ["--add-data", f"{f};{f.parent.relative_to(ROOT)}"]
    for name in LEFT_OUT:
        args += ["--exclude-module", name]
    subprocess.run([sys.executable, "-m", "PyInstaller", *args, str(ROOT / "desktop" / "__main__.py")], check=True, cwd=ROOT)
    out = BUILD / "app" / SLUG
    for junk in out.rglob("__pycache__"):
        shutil.rmtree(junk)
    if bad := [f.name for f in out.rglob("*") if any(b in f.name.lower() for b in NOT_SHIPPED)]:
        sys.exit(f"These can't be in the app, because of their licence: {bad}")
    return out


def nsis() -> Path:
    program = BUILD / f"nsis-{NSIS}" / "makensis.exe"
    if not program.exists():
        packed = BUILD / "nsis.zip"
        urllib.request.urlretrieve(NSIS_URL, packed)
        if hashlib.sha256(packed.read_bytes()).hexdigest() != NSIS_SHA256:
            packed.unlink()
            sys.exit("That isn't the NSIS this was made with, so it was thrown away.")
        with zipfile.ZipFile(packed) as z:
            z.extractall(BUILD)
    return program


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-installer", action="store_true")
    ap.add_argument("--only-installer", action="store_true", help="from the app that was built before")
    args = ap.parse_args()
    BUILD.mkdir(exist_ok=True)
    out = BUILD / "app" / SLUG if args.only_installer else freeze()
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"The app: {out}, {size / 1e6:.0f}MB")
    if not args.no_installer:
        installer = BUILD / f"{product.NAME.replace(' ', '-')}-Setup-{product.VERSION}.exe"
        subprocess.run([str(nsis()), "/V2", "/INPUTCHARSET", "UTF8", f"/DNAME={product.NAME}", f"/DSLUG={SLUG}", f"/DVERSION={product.VERSION}", f"/DFROM={out}", f"/DOUT={installer}", f"/DKB={size // 1024}",
                        f"/DLICENCE={ROOT / 'LICENSE'}", f"/DICON={ROOT / 'desktop' / 'icon.ico'}", str(ROOT / "desktop" / "installer.nsi")], check=True)
        print(f"The installer: {installer}, {installer.stat().st_size / 1e6:.0f}MB")
