"""Merges a StatePatch into a station's state and says what changed, in plain words."""

import re

from . import blend, languages
from .artists import without_artists
from .genres import ALWAYS_AROUND, FOR_YOU, GENRES, INSTRUMENTS, OPPOSITES, family
from .models import USUAL_BPM, USUAL_KEY, StatePatch, StationState

MAX_MOODS, MAX_INSTRUMENTS, MAX_TOPICS, MAX_LYRIC_STYLE = 3, 6, 5, 3

SINGERS = {"any": "whoever suits the genre", "woman": "a woman", "man": "a man", "duet": "a man and a woman", "choir": "a choir", "rap": "a rapper"}


def _is_banned(name: str, exclusions) -> bool:
    return any(name in family(x) for x in exclusions)


def _merge(old, add, remove, limit):
    """Newest requests win when there are too many."""
    kept = [x for x in old if x not in remove and x not in add]
    return tuple((kept + list(dict.fromkeys(add)))[-limit:])


def apply_patch(state: StationState, patch: StatePatch) -> tuple[StationState, list[str]]:
    """Return the new state and a list of changes. No real change means the same state back."""
    new = state.model_dump()
    genre = patch.genre.strip().lower() if patch.genre else None

    mix = blend.genres(patch.blend) if patch.blend else ((genre, 1.0),) if genre and genre != state.genre else ()

    if mix:
        genre = new["genre"] = mix[0][0]
        new["blend"] = mix if len(mix) > 1 else ()
        if genre in GENRES:  # start from the genre's usual sound, then apply the rest
            usual = blend.merged(mix) if len(mix) > 1 else GENRES[genre]
            new["bpm"], new["key"] = usual.bpm, usual.key
            new["moods"], new["instruments"] = tuple(usual.moods), tuple(usual.instruments)
        elif genre == FOR_YOU:  # every song brings its own
            new["bpm"], new["key"], new["moods"], new["instruments"] = USUAL_BPM, USUAL_KEY, (), ()
        new["sound"], new["lead"], new["singer"], new["name"] = "", "", "any", ""  # described the old one
        if state.genre not in dict(mix):  # Hindi for the desi hip-hop isn't Hindi for the synthwave after it
            new["language"] = ""
        if not patch.blend:
            new["balance"] = ()
        elif new["balance"]:  # moving between genres keeps the instruments chosen on the mixer
            new["instruments"], new["lead"] = blend.with_balance(new["instruments"], new["balance"])
    if patch.balance is not None:
        new["balance"] = blend.instruments(patch.balance)
        usual = blend.genre_of(StationState(genre=new["genre"], blend=new["blend"]))
        band = [*new["instruments"], *(usual.instruments if usual else [])]
        if new["balance"]:
            new["instruments"], new["lead"] = blend.with_balance(dict.fromkeys(band), new["balance"])
        else:  # nobody in particular: the genre's own band
            new["instruments"], new["lead"] = tuple(usual.instruments) if usual else (), ""
        new["name"] = ""
    elif patch.add_instruments or patch.remove_instruments or patch.exclude or patch.lead is not None:
        new["balance"] = ()

    if patch.bpm:
        new["bpm"] = patch.bpm
    elif patch.tempo_factor:
        # Relative to the new genre's usual tempo if the genre changed too
        new["bpm"] = round(new["bpm"] * patch.tempo_factor)
    if patch.key:
        new["key"] = patch.key

    clashing = [m for wanted in patch.add_moods for m in OPPOSITES.get(wanted, [])]
    new["moods"] = _merge(new["moods"], patch.add_moods, patch.remove_moods + clashing, MAX_MOODS)

    exclude = [x for x in patch.exclude if x not in ALWAYS_AROUND]
    quieter = patch.remove_instruments + [x for x in patch.exclude if x in ALWAYS_AROUND]

    # Asking for an instrument lifts a ban on it; a ban in the same message wins
    lead = patch.lead if patch.lead != "none" else ""
    wanted = [i for i in [*patch.add_instruments, *([lead] if lead else [])] if not _is_banned(i, patch.exclude)]
    kept_bans = [x for x in new["exclusions"] if not any(w in family(x) for w in wanted)]
    new["exclusions"] = tuple(dict.fromkeys([*kept_bans, *exclude]))
    less = [i for name in quieter for i in family(name)]
    instruments = _merge(new["instruments"], wanted, less, MAX_INSTRUMENTS)
    new["instruments"] = tuple(i for i in instruments if not _is_banned(i, new["exclusions"]))

    if lead is not None:
        new["lead"] = lead
    if new["lead"] not in new["instruments"]:
        new["lead"] = ""
    if patch.singer:
        new["singer"] = patch.singer

    if patch.sound is not None:
        new["sound"] = without_artists(patch.sound)[:160]
    new["sound"] = without_banned(new["sound"], new["exclusions"])
    wishes = [(w, languages.only_a_language(w)) for w in patch.add_lyric_style]
    told = [patch.language] if patch.language is not None else [x for _, x in wishes if x is not None]
    if told:
        new["language"] = told[-1]
    less = [x.lower().strip() for x in patch.remove_lyric_style if x.strip()]
    gone = [w for w in new["lyric_style"] if any(x in ("all", "everything") or x in w.lower() or w.lower() in x for x in less)]
    new["lyric_style"] = _merge(new["lyric_style"], [w for w, x in wishes if x is None], gone, MAX_LYRIC_STYLE)
    if patch.station_type:
        new["station_type"] = patch.station_type
    gone = [t for t in state.topics if any(x.lower() in (t.lower(), "all") for x in patch.remove_topics)]
    new["topics"] = _merge(new["topics"], patch.add_topics, gone, MAX_TOPICS)
    if patch.clean_mode is not None:
        new["clean_mode"] = patch.clean_mode

    updated = StationState(**new)
    if updated == state:
        return state, []
    return updated.model_copy(update={"revision": state.revision + 1}), describe(state, updated)


def without_banned(sound: str, exclusions) -> str:
    """"filtered disco loops, robotic vocoder hook" with the vocoder banned is "filtered disco loops"."""
    names = {w for x in exclusions for n in family(x) for w in (n, *INSTRUMENTS.get(n, []))}
    if not names or not sound:
        return sound
    bad = re.compile(r"(?i)(?<!no )(?<!without )\b(?:" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")\b")
    return ", ".join(p for p in re.split(r"\s*,\s*", sound) if not bad.search(p))


def describe(old: StationState, new: StationState) -> list[str]:
    out = []
    if new.name and new.name != old.name:
        out.append(f"station: {new.name}")
    if new.blend and new.blend != old.blend:
        out.append(f"mix: {blend.shares(new.blend)}")
    elif new.genre != old.genre or new.blend != old.blend:
        out.append(f"genre: {old.genre} → {new.genre}")
    if new.bpm != old.bpm:
        out.append(f"tempo: {old.bpm} → {new.bpm} BPM")
    if new.key != old.key:
        out.append(f"key: {old.key} → {new.key}")
    for label, before, after in (("mood", old.moods, new.moods), ("instruments", old.instruments, new.instruments),
                                 ("song topics", old.topics, new.topics), ("lyrics", old.lyric_style, new.lyric_style)):
        parts = [f"+{x}" for x in after if x not in before] + [f"−{x}" for x in before if x not in after]
        if parts:
            out.append(f"{label}: {', '.join(parts)}")
    if new.language != old.language:
        out.append(f"sung in: {old.language or 'English'} → {new.language or 'English'}")
    if new.balance and new.balance != old.balance:
        out.append(f"band: {blend.shares(new.balance)}")
    if new.lead != old.lead and (new.lead or new.genre == old.genre):
        out.append(f"in front: {new.lead or 'nobody in particular'}")
    if new.singer != old.singer and (new.singer != "any" or new.genre == old.genre):
        out.append(f"singer: {SINGERS[new.singer]}")
    if new.sound and new.sound != old.sound:
        out.append(f"sound: {new.sound}")
    out += [f"never play: {x}" for x in new.exclusions if x not in old.exclusions]
    out += [f"allowed again: {x}" for x in old.exclusions if x not in new.exclusions]
    if new.station_type != old.station_type:
        out.append(f"station type: {old.station_type.value} → {new.station_type.value}")
    if new.clean_mode != old.clean_mode:
        out.append(f"clean mode: {'on' if new.clean_mode else 'off'}")
    return out
