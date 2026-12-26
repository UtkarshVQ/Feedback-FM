"""The style description sent to the music model. Edit the wording here.

Short and vivid beats long and general. In listening tests "warm electric piano,
finger snaps" beat "polished radio-ready production, full arrangement", and the
same description with extra words added did worse than without them.

An instrument somebody asked for comes first, is said three times, and has few others around it.
As one more word in a list the model mostly ignores it (docs/PLAN.md has the numbers).
"""

import re

from .artists import without_artists
from .genres import GENRES
from .models import Arrangement, StationState, StationType

DEFAULT_VOICE = "expressive lead vocal"
DELIVERY = {StationType.vocal: "natural and heartfelt", StationType.unhinged: "comedy song, overly serious and dramatic"}

SINGERS = {"woman": "expressive female lead vocal", "man": "expressive male lead vocal", "duet": "male and female duet, trading lines",
           "choir": "sung by a full gospel choir from start to finish, massed voices in harmony, no solo singer", "rap": "confident rapped vocals, rhythmic flow"}
AROUND = 2        # other instruments named when one is in the spotlight
LONGEST = 500     # the model reads 512 characters
LOUD = re.compile(r"(?i)\b(?:shout|scream|growl|gritty|MC )")


def _pace(state: StationState) -> str:
    """The model keeps to the tempo but may play it at half time, so a tempo far from the genre's own is said in words too."""
    genre = GENRES.get(state.genre)
    change = state.bpm / genre.bpm if genre else 1
    return "fast and driving, busy double-time drums" if change >= 1.15 else "slow and unhurried, spacious half-time drums" if change <= 0.87 else ""


def _voice(state: StationState, band: Arrangement) -> str:
    genre = GENRES.get(state.genre)
    voice = SINGERS.get(state.singer) or band.voice or (genre.voice if genre else DEFAULT_VOICE)
    if "shouting" in state.exclusions:
        calm = [x for x in voice.split(", ") if not LOUD.search(x)]
        voice = ", ".join([*calm, "clean smooth singing"])
    return voice


def style_prompt(state: StationState, band: Arrangement | None = None) -> str:
    band, genre = band or Arrangement(), GENRES.get(state.genre)
    own_moods = [m for m in state.moods if not genre or m not in genre.moods]  # the genre already implies its usual ones
    detail = {**(genre.detail if genre else {}), **band.parts}
    kinds = {i: detail.get(i, i) for i in state.instruments}
    star = state.lead or band.star
    others = [k for i, k in kinds.items() if i != star]
    if band.words:
        phrases = [x.strip() for x in band.words.split(",") if x.strip()]
        mine = next((x for x in phrases if star and star in x.lower()), None)
        kinds[star] = mine or kinds.get(star, star)
        others = [x for x in phrases if x != mine]
    elif band.guest:
        others.append(band.guest)
    if star:
        others = others[:AROUND]
        kind = kinds.get(star) or star
        first = ["" if state.has_vocals else "Instrumental", f"{star} solo", kind if kind != star else "", *own_moods, genre.sound if genre else state.genre, _pace(state)]
        plays = "in the intro and between the lines" if state.has_vocals else "from start to finish"
        parts = [", ".join(x for x in first if x), f"Prominent {star} melody {plays}"]
    else:
        parts = [", ".join(x for x in ["" if state.has_vocals else "instrumental", *own_moods, genre.sound if genre else state.genre, _pace(state)] if x)]
    rest = [without_artists(state.sound) if state.sound else "", *others, band.colour if not band.words else ""]
    if any(rest):
        parts.append(", ".join(x for x in rest if x))
    if state.has_vocals:
        how = "" if star and state.station_type == StationType.vocal else f", {DELIVERY[state.station_type]}"
        parts.insert(2 if star else 1, _voice(state, band) + how)
    out = ". ".join(parts)
    return out if len(out) <= LONGEST else out[:LONGEST].rsplit(",", 1)[0]


def with_solo(text: str, star: str) -> str:
    """The words for the music model, with the star instrument opening the song and playing a solo after the first chorus.

    Section tags are what the model follows most closely. The listener never sees these."""
    if not star:
        return text
    opening = f"[Intro - {star}]"
    text = re.sub(r"^\[Intro\b[^\]]*\]", lambda _: opening, text) if text.startswith("[Intro") else f"{opening}\n\n{text}"
    sections = text.split("\n\n")
    after = next((i for i, x in enumerate(sections) if x.startswith("[Chorus")), len(sections) // 2)
    return "\n\n".join([*sections[:after + 1], f"[{star.title()} Solo]", *sections[after + 1:]])
