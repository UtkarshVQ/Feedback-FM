"""Type corrections and see how the station would understand them.

    .venv/Scripts/python scripts/try_it.py

Type "play" to hear the mock band play the current sound, "lyrics" for a mock
song, "undo everything" to start again, or "quit".
Uses Gemini if there is a key in .env.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from app.config import FIRST_SONG_S, SONG_S, best_available, load_env, load_providers  # noqa: E402
from app.hosts import chosen_hosts  # noqa: E402
from app.models import Context, SongRequest, StationState  # noqa: E402
from app.providers.mock_language import MockLanguage  # noqa: E402
from app.state import apply_patch  # noqa: E402


async def main():
    load_env()
    best_available()
    context = Context(hosts=[(h.name, h.style, h.about) for h in chosen_hosts()])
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
            song = await providers.language.write_lyrics(state, SONG_S[1], turn)
            print(f"\n{song.title}\n\n{song.text}")
        elif text == "play":
            song = await providers.music.generate(SongRequest(state=state, seconds=FIRST_SONG_S, seed=turn), folder)
            print(f"Playing {song.path}")
            os.startfile(song.path) if hasattr(os, "startfile") else None
        else:
            result = await providers.language.interpret(text, state, context)
            state, changes = apply_patch(state, result.patch)
            for line in [*([f"{result.action} {result.target or ''}".strip()] if result.action else []), *changes]:
                print(f"   ✓ {line}")
            for note in result.notes:
                print(f"   ? {note}")
            said = result.replies or ([] if result.action else await MockLanguage().talk("change" if changes else "unclear", state, changes or result.notes, turn, context))
            context.talk += [f"Listener: {text}", *(f"{x.host}: {x.text}" for x in said)]
            for line in said:
                print(f"{line.host}: {line.text}")


asyncio.run(main())
