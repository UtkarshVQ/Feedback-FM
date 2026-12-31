"""Starts the bot. The first time, it asks for the bot's token and keeps it in .env, on this computer only."""

import logging
import os
import re
import sys
from pathlib import Path

import discord

ENV = Path(__file__).resolve().parent.parent / ".env"
LINE = "DISCORD_TOKEN="


def saved() -> str:
    if token := os.getenv("DISCORD_TOKEN", "").strip():
        return token
    lines = ENV.read_text(encoding="utf-8-sig").splitlines() if ENV.exists() else []
    return next((x.removeprefix(LINE).strip().strip("\"'") for x in lines if x.startswith(LINE)), "")


def ask() -> str:
    print("The bot needs a token: its password for Discord. The README says how to get one, in about two minutes.\nDon't share it. Whoever has it can be your bot.\n")
    while True:
        try:
            token = input("Paste the token here and press Enter: ").strip().strip("\"'")
        except (EOFError, KeyboardInterrupt):
            sys.exit(1)
        if re.fullmatch(r"[\w-]{20,}\.[\w-]{4,}\.[\w-]{20,}", token):
            return token
        print("That doesn't look like a token. It has two dots in it, and comes from the Bot page, not from General Information.")


def main() -> None:
    from .client import Bot
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(message)s", datefmt="%H:%M")
    token = saved()
    if fresh := not token:
        token = ask()
        ENV.write_text(f"{LINE}{token}\n", encoding="utf-8")
        print("Saved in .env, on this computer only.")
    print("Connecting to Discord. Close this window or press Ctrl+C to switch the bot off.")
    try:
        Bot().run(token, log_handler=None)
    except discord.LoginFailure:
        if fresh:
            ENV.unlink(missing_ok=True)
        sys.exit("Discord doesn't accept this token. Make a new one on the Bot page (Reset Token), delete the .env file here and start again.")
    except discord.PrivilegedIntentsRequired:
        sys.exit("Discord refused the connection.")
    except (OSError, discord.HTTPException, discord.GatewayNotFound) as e:
        sys.exit(f"Couldn't reach Discord ({type(e).__name__}). Is the internet working?")


if __name__ == "__main__":
    main()
