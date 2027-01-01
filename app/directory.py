"""The list of public stations (directory/ in the project), from the side of whoever is on it or looks at it.

Its address is kept in the project on GitHub, so the list can move without everybody needing a new version of the app.
"""

import os
import re
import time

import httpx

WHERE = "https://raw.githubusercontent.com/UtkarshVQ/Feedback-FM/main/directory/address.json"
GOOD = re.compile(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+|http://127\.0\.0\.1:\d+")
STATION = re.compile(r"https://(?!api\.)[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com")
NOT_OPEN = "The list of public stations isn't open yet"
AWAY = "The list of public stations can't be reached right now"
KNOWN_S, AGAIN_S = 900, 30
_known = ("", float("-inf"))


class NoList(Exception):
    """Why there's nothing to see, in words for people."""


async def address() -> str:
    """Where the list is."""
    global _known
    if here := os.getenv("FEEDBACK_DIRECTORY", "").strip():
        return here
    found, until = _known
    if time.monotonic() > until:
        try:
            async with httpx.AsyncClient(timeout=8) as web:
                found = str((await web.get(WHERE)).raise_for_status().json()["address"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            if not found:
                raise NoList(AWAY) from e
        if found and not GOOD.fullmatch(found):
            found = ""
        _known = found, time.monotonic() + (KNOWN_S if found else AGAIN_S)
    if not found:
        raise NoList(NOT_OPEN)
    return found


async def _ask(path: str, say: dict | None = None, limit_s: float = 15) -> dict:
    where = await address()
    try:
        async with httpx.AsyncClient(timeout=limit_s) as web:
            r = await (web.get(where + path) if say is None else web.post(where + path, json=say))
            out = r.raise_for_status().json()
    except (httpx.HTTPError, ValueError) as e:
        raise NoList(AWAY) from e
    if not isinstance(out, dict):
        raise NoList(AWAY)
    return out


async def here(station: str, limit_s: float = 15) -> dict:
    """Tell it to have a look at this station. It answers with {"listed": ...}, and why not."""
    return await _ask("/api/here", {"address": station}, limit_s)


async def stations() -> list[dict]:
    found = (await _ask("/api/stations")).get("stations")
    return [s for s in found if isinstance(s, dict) and isinstance(s.get("id"), str) and isinstance(s.get("address"), str) and STATION.fullmatch(s["address"])] if isinstance(found, list) else []


async def report(id_: str) -> None:
    await _ask("/api/report", {"id": id_})
