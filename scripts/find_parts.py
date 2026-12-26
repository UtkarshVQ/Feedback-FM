"""Works out who plays when in songs saved before the radio did that by itself, for the colours behind the lyrics.

    ..\\ACE-Step-1.5\\.venv\\Scripts\\python scripts\\find_parts.py      # needs ACE-Step's Python. About 2 seconds a song on the GPU

Only adds that to the songs' cards; nothing else about them changes, and songs that have it are skipped.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from music_server import listen  # noqa: E402


def save(path: Path, card: dict, **how) -> None:
    new = path.with_suffix(".new")
    new.write_text(json.dumps(card, ensure_ascii=False, **how), encoding="utf-8")
    new.replace(path)


def band_of(song: Path) -> Path:
    return next((p for p in song.parent.glob(f"{song.stem}[._]band.*")), song)


if __name__ == "__main__":
    ours = ROOT / "assets" / "analysis.json"
    cards = json.loads(ours.read_text(encoding="utf-8"))
    for file, analysis in cards.items():
        if not analysis.get("parts"):
            analysis["parts"] = listen.parts(str(band_of(ROOT / "assets" / file)))
            print(file, ", ".join(analysis["parts"]))
    save(ours, cards)
    for path in sorted((ROOT / "data" / "saved").glob("*.json")):
        card = json.loads(path.read_text(encoding="utf-8"))
        if card["analysis"].get("parts"):
            continue
        song = Path(card["track"].get("band_file") or card["track"]["file"])
        card["analysis"]["parts"] = listen.parts(str(song if song.is_absolute() else path.parent / song))
        save(path, card)
        print(card["track"]["title"], ", ".join(card["analysis"]["parts"]))
