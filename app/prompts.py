"""The style description sent to the music model. Edit the wording here.

Short and vivid beats long and general: "warm electric piano, finger snaps" made
better songs than "polished radio-ready production, catchy, full arrangement".
"""

from .genres import GENRES
from .models import StationState, StationType

DEFAULT_VOICE = "expressive lead vocal"
DELIVERY = {StationType.vocal: "comedy song sung with total sincerity, overly serious and dramatic",
            StationType.unhinged: "unhinged comedy song, wildly theatrical delivery, chaotic and absurd"}


def style_prompt(state: StationState) -> str:
    genre = GENRES.get(state.genre)
    parts = [genre.sound if genre else state.genre]
    if state.has_vocals:
        parts.append(genre.voice if genre else DEFAULT_VOICE)
    else:
        parts.insert(0, "instrumental")
    parts += [genre.detail.get(i, i) if genre else i for i in state.instruments]
    parts += state.moods
    if state.has_vocals:
        parts.append(DELIVERY[state.station_type])
    return ", ".join(parts)
