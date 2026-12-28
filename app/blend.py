"""The mixer: a station between genres, and a band with some instruments closer to the front than others.

The page sends weights ("rock" 0.6, "jazz" 0.4). A mix of genres becomes one genre of its own, with a
tempo in between and players from both, so everything else treats it like any other.
"""

import math
import random

from .genres import FOR_YOU, GENRES, INSTRUMENT_GROUPS, INSTRUMENTS, OPPOSITES, Genre
from .models import StationState

MOST = 5        # on the mixer. One song only ever joins two: with more the music model loses the beat and the plot
LEAST = 0.04    # a smaller share than this is dropped
IN_FRONT = 0.6  # an instrument with this much of the balance plays the tune in every song. Otherwise they take turns
BAND = 6
FAR = 1.6      # tempos further apart than this are counted at half or double time
Mix = tuple[tuple[str, float], ...]
RHYTHM = {*INSTRUMENT_GROUPS["Rhythm"], *INSTRUMENT_GROUPS["Bass"]}


def tidy(weights: dict[str, float], known) -> Mix:
    """The largest few, as shares of one, largest first."""
    top = sorted(((k, w) for k, w in weights.items() if k in known and w > 0 and math.isfinite(w)), key=lambda x: -x[1])[:MOST]
    top = [(k, w) for k, w in top if w >= LEAST * sum(x for _, x in top)]
    whole = sum(w for _, w in top)
    return tuple((k, round(w / whole, 2)) for k, w in top)


def genres(weights: dict[str, float]) -> Mix:
    return ((FOR_YOU, 1.0),) if max(weights, key=weights.get, default="") == FOR_YOU else tidy(weights, GENRES)


def instruments(weights: dict[str, float]) -> Mix:
    return tidy(weights, INSTRUMENTS)


def _tempo(mix: Mix) -> int:
    """In between. Tempos far apart meet at half or double time: 76 reggae joins 174 drum and bass as 152."""
    first = GENRES[mix[0][0]].bpm
    near = [b if 1 / FAR < b / first < FAR else min((b / 2, b, b * 2), key=lambda x: abs(math.log(x / first))) for b in (GENRES[g].bpm for g, _ in mix)]
    return round(math.exp(sum(w * math.log(b) for b, (_, w) in zip(near, mix)) / sum(w for _, w in mix)))


def _band(mix: Mix) -> list[str]:
    band: list[str] = []
    for g, w in mix:
        for i in GENRES[g].instruments[:max(1, round(w * (BAND + 1)))]:
            one_bass = i in INSTRUMENT_GROUPS["Bass"] and any(x in INSTRUMENT_GROUPS["Bass"] for x in band)
            if i not in band and not one_bass:
                band.append(i)
    band = band[:BAND]
    # Many small shares leave no room for whoever holds it together, though most of the genres have them
    for kind in ({"drums"}, set(INSTRUMENT_GROUPS["Bass"])):
        has = [next((i for i in GENRES[g].instruments if i in kind), None) for g, _ in mix]
        if not kind & set(band) and sum(w for (_, w), i in zip(mix, has) if i) > 0.5:
            if len(band) == BAND:
                band.remove([i for i in band if i != "drums"][-1])
            band.append(next(i for i in has if i))
    return band


def merged(mix: Mix) -> Genre:
    parts = [GENRES[g] for g, _ in mix]
    names = [g for g, _ in mix]
    even = mix[0][1] < 0.6
    head = f"{names[0]} and {names[1]} fusion" if even else f"{names[0]} with strong {names[1]} influences"
    if len(mix) > 2:
        head += f", a touch of {names[2]}"
    # The music model listens to what comes first, so in an even mix the second genre's sound does: the first has the voice and the tune
    detail = {k: v for g in reversed(parts) for k, v in g.detail.items()}
    if mix[1][1] >= 0.3 and "drums" in parts[1].detail:  # the drums of one under the tunes of the other: that is how fusions are recognised
        detail["drums"] = parts[1].detail["drums"]
    moods = list(parts[0].moods)
    moods += [m for m in parts[1].moods if m not in moods and not any(x in moods for x in OPPOSITES.get(m, []))]
    voice = parts[0].voice
    if any("rap" in g.voice for g in parts[1:]) and "rap" not in voice:
        voice += ", rapped verses"
    return Genre([], _tempo(mix), parts[0].key, moods[:3], _band(mix), ", ".join([head, *(g.sound for g in (parts[1::-1] if even else parts[:2]))]), voice, detail)


def led(state: StationState, recent, rng: random.Random | None = None, first: str = "") -> StationState:
    """The next song of a mix. One song seldom lands halfway: the music model follows whichever genre comes first.
    So the genres take turns at the front, as often as the mixer says, each with one of the others for company."""
    shares, rng = dict(state.blend), rng or random.Random(0)
    been = [g for g in recent if g in shares]
    first = first if first in shares else max(shares, key=lambda g: shares[g] * (len(been) + 1) - been.count(g))
    others = {g: w for g, w in shares.items() if g != first}
    second = rng.choices(list(others), list(others.values()))[0]
    if first == state.genre and len(shares) == 2:
        return state
    part = round(min(0.85, max(0.55, shares[first] / (shares[first] + shares[second]))), 2)
    mix = ((first, part), (second, round(1 - part, 2)))
    before, now = merged(state.blend), merged(mix)
    # What the listener set by hand stays
    new = {"blend": mix, "genre": first, "bpm": now.bpm if state.bpm == before.bpm else state.bpm, "key": now.key if state.key == before.key else state.key,
           "moods": tuple(now.moods) if state.moods == tuple(before.moods) else state.moods}
    if state.balance:
        new["instruments"], new["lead"] = with_balance(now.instruments, state.balance)
        new["instruments"] = tuple(i for i in new["instruments"] if i not in state.exclusions)
    elif state.instruments == tuple(before.instruments):
        new["instruments"] = tuple(now.instruments)
    return state.model_copy(update=new)


def genre_of(state: StationState) -> Genre | None:
    """What this station plays, mixed or not. None for a genre we don't know."""
    return merged(state.blend) if len(state.blend) > 1 else GENRES.get(state.genre)


def in_words(state: StationState) -> str:
    """For the songwriter and the listener: "rock and jazz"."""
    names = [g for g, _ in state.blend] or [state.genre]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def shares(mix: Mix) -> str:
    return ", ".join(f"{round(w * 100)}% {name}" for name, w in mix)


def with_balance(band, balance: Mix) -> tuple[tuple[str, ...], str]:
    """The band with these instruments at the front of it, and which one plays the tune. Somebody still has to keep time."""
    picked = [i for i, _ in balance]
    lead = picked[0] if balance and balance[0][1] >= IN_FRONT else ""
    return tuple([*picked, *(i for i in band if i in RHYTHM and i not in picked)][:BAND]), lead
