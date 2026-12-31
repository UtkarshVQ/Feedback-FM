"""Which links the bot may open. Anyone in a server can type one, so only stations get through."""

import os
import re

_NAME = r"(?!api\b)[a-z0-9]+(?:-[a-z0-9]+)+"
_LINK = re.compile(rf"\s*<?(?:feedbackfm://join/|https://)?({_NAME})(?:\.trycloudflare\.com)?/?(?:[?#][^\s>]*)?>?\s*", re.I)


def station(link: str) -> str | None:
    """The address of a station, or None. Only a name counts, and only under the one domain that stations live on:
    otherwise somebody could have the bot open addresses inside its owner's network."""
    m = _LINK.fullmatch(link[:300])
    if m and len(m[1]) <= 63:
        return f"https://{m[1].lower()}.trycloudflare.com"
    here = os.getenv("STATION_FOR_TESTS", "")  # set by whoever runs the bot, never by somebody in a server
    return here if here and link.strip().partition("#")[0].rstrip("/") == here else None


def code(link: str) -> str:
    """What makes it a link for Discord: with this, the station lets the bot use its controls."""
    m = re.search(r"#remote=([\w-]{16,80})>?\s*$", link[:300])
    return m[1] if m else ""
