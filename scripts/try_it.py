"""Type corrections and see how the station would understand them.

    .venv/Scripts/python scripts/try_it.py

Type "play" to hear the mock band play the current sound, "lyrics" for a mock
comedy song, "undo everything" to start again, or "quit".
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from app.config import load_providers  # noqa: E402
from app.models import SongRequest, StationState  # noqa: E402
from app.state import apply_patch  # noqa: E402


async def main():
    providers, state, folder, turn = load_providers(), StationState(), Path(tempfile.mkdtemp(prefix="radio_")), 0
    while True:
        print(f"\n[{state.genre} | {state.bpm} BPM | {state.key} | {', '.join(state.moods)} | {', '.join(state.instruments)}"
              f" | never: {', '.join(state.exclusions) or 'nothing'} | {state.station_type.value}]")
        try:
            text = input("You: ").strip()
        except EOFError:
            return
        turn += 1
        if text == "quit":
            return
        if text == "undo everything":
            state = StationState()
        elif text == "lyrics":
            song = await providers.language.write_lyrics(state, 90, turn)
            print(f"\n{song.title}\n\n{song.text}")
        elif text == "play":
            song = await providers.music.generate(SongRequest(state=state, seconds=30, seed=turn), folder)
            print(f"Playing {song.path}")
            os.startfile(song.path) if hasattr(os, "startfile") else None
        else:
            result = await providers.language.interpret(text, state)
            state, changes = apply_patch(state, result.patch)
            for line in changes:
                print(f"   ✓ {line}")
            for note in result.notes:
                print(f"   ? {note}")
            print("DJ:", await providers.language.dj_line("change" if changes else "unclear", state, changes or result.notes, turn))


asyncio.run(main())
