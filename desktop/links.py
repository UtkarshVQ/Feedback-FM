"""The links people are sent. In a browser they are ordinary web addresses; with the app they become feedbackfm://join/<name>."""

import re

SCHEME = "feedbackfm"
_NAME = r"(?!api\b)[a-z0-9]+(?:-[a-z0-9]+)+"
_LINK = re.compile(rf"\s*(?:{SCHEME}://join/|https://)?({_NAME})(?:\.trycloudflare\.com)?/?(?:[?#]\S*)?\s*", re.I)


def station(link: str) -> str | None:
    """The address of somebody's station, or None. A web page can hand the app any link it likes, so nothing else gets through:
    only a name, and only under the one domain that stations live on."""
    m = _LINK.fullmatch(link[:300])
    return f"https://{m[1].lower()}.trycloudflare.com" if m and len(m[1]) <= 63 else None
