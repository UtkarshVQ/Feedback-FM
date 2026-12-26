"""The style description sent to the music model. Edit the wording here.

Short and vivid beats long and general. In listening tests "warm electric piano,
finger snaps" beat "polished radio-ready production, full arrangement", and the
same description with extra words added did worse than without them.
"""

from .artists import without_artists
from .genres import GENRES
from .models import StationState, StationType

DEFAULT_VOICE = "expressive lead vocal"
DELIVERY = {StationType.vocal: "natural and heartfelt", StationType.unhinged: "comedy song, overly serious and dramatic"}

SINGERS = {"woman": "expressive female lead vocal", "man": "expressive male lead vocal", "duet": "male and female duet, trading lines",
           "choir": "choir vocals, many voices singing together", "rap": "confident rapped vocals, rhythmic flow"}


def style_prompt(state: StationState) -> str:
    genre = GENRES.get(state.genre)
    parts = [genre.sound if genre else state.genre]
    if state.has_vocals:
        parts.append(SINGERS.get(state.singer) or (genre.voice if genre else DEFAULT_VOICE))
    if state.lead:  # said first and twice: that is what the model listens to most
        parts.insert(0, f"{state.lead} solo, {state.lead} plays the lead melody throughout")
    if not state.has_vocals:
        parts.insert(0, "instrumental")
    if state.sound:  # what the listener described, in more detail than a genre name
        parts.append(without_artists(state.sound))
    detail = {"vocoder": "robotic vocoder vocals" if state.has_vocals else "vocoder melody", **(genre.detail if genre else {})}
    said = " ".join(parts)  # don't ask for the vocoder twice
    parts += [detail.get(i, i) for i in state.instruments if not (i == "vocoder" and "vocoder" in said) and i != state.lead]
    if state.lead:
        parts.append(f"{state.lead} up front in the mix")
    # The genre already implies its usual moods, so only mention the listener's own
    parts += [m for m in state.moods if not genre or m not in genre.moods]
    if state.has_vocals:
        parts.append(DELIVERY[state.station_type])
    return ", ".join(parts)
