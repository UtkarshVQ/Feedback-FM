"""The style description sent to the music model. Edit the wording here.

Short and vivid beats long and general. In listening tests "warm electric piano,
finger snaps" beat "polished radio-ready production, full arrangement", and the
same description with extra words added did worse than without them.
"""

from .genres import GENRES
from .models import StationState, StationType

DEFAULT_VOICE = "expressive lead vocal"
DELIVERY = {StationType.vocal: "natural and heartfelt", StationType.unhinged: "comedy song, overly serious and dramatic"}


def style_prompt(state: StationState) -> str:
    genre = GENRES.get(state.genre)
    parts = [genre.sound if genre else state.genre]
    if state.has_vocals:
        parts.append(genre.voice if genre else DEFAULT_VOICE)
    else:
        parts.insert(0, "instrumental")
    parts += [genre.detail.get(i, i) if genre else i for i in state.instruments]
    # The genre already implies its usual moods, so only mention the listener's own
    parts += [m for m in state.moods if not genre or m not in genre.moods]
    if state.has_vocals:
        parts.append(DELIVERY[state.station_type])
    return ", ".join(parts)
