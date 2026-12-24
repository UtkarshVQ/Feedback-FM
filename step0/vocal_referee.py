"""Add vocal levels to clips made before the music server measured them.

Run with ACE-Step's Python while its server is off:

    ..\\ACE-Step-1.5\\.venv\\Scripts\\python step0\\vocal_referee.py output/comedy output/radio
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "music_server"))
from vocals import vocal_levels  # noqa: E402

for folder in sys.argv[1:]:
    for path in sorted((HERE / folder).glob("*.flac")):
        timing = path.with_suffix(".lyrics.json")
        data = json.loads(timing.read_text(encoding="utf-8")) if timing.exists() else {"lines": []}
        timing.write_text(json.dumps({**data, **vocal_levels(str(path))}, indent=1), encoding="utf-8")
        print(path.stem, flush=True)
