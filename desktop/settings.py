"""The listener's choices, kept in the same .env file the radio reads."""

import json
import os
import re

from app.places import HOME, SETTINGS

CHOICES = {"GEMINI_API_KEY", "LIVE", "ENGINE_SPEED"}  # what the first page may change
WINDOW = HOME / "window.json"


def read(name: str) -> str:
    if SETTINGS.exists():
        for line in SETTINGS.read_text(encoding="utf-8-sig").splitlines():
            key, equals, value = line.partition("=")
            if equals and key.strip() == name:
                return value.split(" #")[0].strip().strip("\"'")
    return ""


def write(name: str, value: str) -> None:
    if name not in CHOICES or not re.fullmatch(r"[\w.-]{0,200}", value):
        raise ValueError(name)
    lines = SETTINGS.read_text(encoding="utf-8-sig").splitlines() if SETTINGS.exists() else ["# The radio's settings. Never share this file: your Gemini key is in it."]
    kept = [line for line in lines if line.partition("=")[0].strip() != name]
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    part = SETTINGS.with_name(".env.part")
    part.write_text("\n".join([*kept, *([f"{name}={value}"] if value else [])]) + "\n", encoding="utf-8")
    os.replace(part, SETTINGS)


def window() -> dict:
    """Where the window was, and how big."""
    try:
        was = json.loads(WINDOW.read_text(encoding="utf-8"))
        return {k: int(was[k]) for k in ("x", "y", "width", "height")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def keep_window(**where) -> None:
    try:
        WINDOW.write_text(json.dumps(where), encoding="utf-8")
    except OSError:
        pass
