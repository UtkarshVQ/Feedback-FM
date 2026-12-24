"""The style description sent to the music model. Edit the wording here."""

from .genres import GENRES
from .models import StationState, StationType

FINISH = "polished radio-ready production, catchy, full arrangement"
DEFAULT_VOICE = "expressive lead vocal"


def style_prompt(state: StationState) -> str:
    genre = GENRES.get(state.genre)
    parts = [genre.sound if genre else state.genre, *state.instruments]
    parts += [f"{m} mood" for m in state.moods]
    if state.has_vocals:
        parts.append(genre.voice if genre else DEFAULT_VOICE)
        if state.station_type is StationType.unhinged:
            parts.append("comedy song sung completely seriously")
    else:
        parts.insert(0, "instrumental")
    return ", ".join([*parts, FINISH])
