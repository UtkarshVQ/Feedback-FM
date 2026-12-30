"""Has an RJ said that something will change? As a plan or a fact, not as an offer ("we can", "say the word")."""

import re

DOING = (r"clear(?:ed|ing)?|put(?:ting)?|play(?:ing)? something|switch(?:ed|ing)?|chang(?:e|ed|ing)|slow(?:ed|ing)?|drop(?:ped|ping)?|swap(?:ped|ping)?"
         r"|dial(?:ed|ing)?|bring(?:ing)?|queue(?:d|ing)?|find|turn(?:ed|ing)?|strip(?:ped|ping)?|add(?:ed|ing)?|try something|tighten(?:ed|ing)?|match(?:ed|ing)?|lin(?:e|ed|ing) up|steer(?:ed|ing)?|stick(?:ing)?")
PROMISE = re.compile(rf"(?i)\b(?:I'll|I will|we'll|we will|let me|let's|I've|I'm|we're)\b[^.?!]{{0,20}}?\b(?:{DOING})\b")


def promised(said: str) -> bool:
    return bool(PROMISE.search(said.replace("\u2019", "'")))
