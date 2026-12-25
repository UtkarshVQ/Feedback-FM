"""The two RJs. A host is a name, a voice and a manner: edit them freely.

Voices are Kokoro's: scripts/hear_voices.py makes samples to choose from.
"""

import os
from typing import Literal, NamedTuple

Style = Literal["dry", "lively"]


class Host(NamedTuple):
    name: str
    voice: str
    style: Style
    about: str

    @property
    def speed(self) -> float:
        return 1.0 if self.style == "dry" else 1.1


HOSTS = {
    "rakim": Host("Rakim", "am_michael", "dry",
                  "a man who has worked nights at small radio stations for years. Thinks most songs are thirty seconds too long and says so. "
                  "Keeps a grudge against the station's coffee machine. Secretly proud of the good songs."),
    "luna": Host("Luna", "af_heart", "lively",
                 "a woman who treats every song like it is the first song anyone ever made. Has a theory about everything. "
                 "Gets the listener's requests half a second before they finish asking."),
}

MANNER = {
    "dry": "Dry and deadpan. Understated, quick, a little weary, fond of the listener underneath. Never explains the joke, never uses exclamation marks.",
    "lively": "High-energy, warm and fast. Delighted by small things. Teases kindly. Still talks like a person, not an advert.",
}


def chosen_hosts() -> list[Host]:
    """From the RJ, RAKIM_STYLE and LUNA_STYLE settings."""
    want = os.getenv("RJ", "rakim").strip().lower()
    names = list(HOSTS) if want == "both" else [want] if want in HOSTS else ["rakim"]
    return [with_style(HOSTS[n], os.getenv(f"{n.upper()}_STYLE", HOSTS[n].style)) for n in names]


def with_style(host: Host, style: str) -> Host:
    return host._replace(style=style) if style in MANNER else host
