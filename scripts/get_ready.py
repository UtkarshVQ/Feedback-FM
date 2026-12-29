"""What start.bat does before the first start: ask for the Gemini key, and download what isn't here yet.

    .venv/Scripts/python scripts/get_ready.py           # everything
    .venv/Scripts/python scripts/get_ready.py --mock    # only the key: no downloads
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
KEY_LINE = "GEMINI_API_KEY="


def ask(question: str) -> str:
    try:
        return input(question).strip()
    except EOFError:  # nobody is there to answer
        return ""


def make_env(env: Path, example: Path) -> None:
    """Ask for the key once. Whoever skips it isn't asked again."""
    if env.exists():
        return
    print("The RJ talks and writes the songs through Google's Gemini. A key is free: https://aistudio.google.com/apikey (leave billing off).")
    key = ask("Paste your key here and press Enter, or just press Enter to do without: ")
    while key and not re.fullmatch(r"[\w.-]{20,}", key):
        key = ask("That doesn't look like a key. Try again, or just press Enter to do without: ")
    env.write_text(example.read_text(encoding="utf-8").replace(f"{KEY_LINE}\n", f"{KEY_LINE}{key}\n", 1), encoding="utf-8")
    print("Saved in .env, on this computer only." if key else "The RJ will understand simple requests only. You can add a key to .env later.")


if __name__ == "__main__":
    make_env(ROOT / ".env", ROOT / ".env.example")
    if "--mock" not in sys.argv:
        import get_models

        from app import product
        from app.config import load_env
        load_env()
        if not product.music_python().exists():
            sys.exit(f"The music model isn't set up: there is no {product.music_python()}. See the README, or try the radio without it: start.bat --mock")
        if left := get_models.wanted().missing():
            ask(f"Still to download, once: {sum(f['size'] for f in left) / 1e9:.1f}GB of voices and models. Press Enter to begin. If it is interrupted, start again and it goes on where it stopped. ")
            get_models.get()
