"""Checks on anything a listener suggests and anything the AI writes.

Gemini is also told these rules and judges the harder cases. This is the part that
always runs, with or without it.
"""

import re

from .artists import find_artist

NEVER = re.compile(r"(?i)\b(rap(?:e|ed|ist|ing(?= (?:her|him|them|a )))|molest\w*|p[a]?edo\w*|incest|child porn|nazis?|hitler|heil|white power|ethnic cleansing|"
                   r"lynch\w*|kill (?:your|my|him|her)self|hang yourself|suicide|school shoot\w*|(?:make|build) a bomb|terroris\w+)\b")
PICKING_ON = re.compile(r"(?i)\b(make fun of|making fun of|mock(?:ing)?|roast(?:ing)?|humiliat\w+|bully\w*|insult(?:ing)?|embarrass(?:ing)?|diss(?:ing)?)\b"
                        r"(?!\s+(?:myself|me|yourself|this station|the radio|the rj|rakim|luna|coffee|potato|chicken))")
STRONG = re.compile(r"(?i)\b(f+u+c+k\w*|motherf\w+|sh[i1]t\w*|bullsh\w+|bitch\w*|bastard\w*|cunt\w*|dick(?:head)?s?|cock(?:s|sucker\w*)?|pussy|asshole\w*|arsehole\w*|"
                    r"wank\w*|twat\w*|slut\w*|whore\w*|damn|goddamn|piss(?:ed)?|cocaine|heroin|weed|blunts?|orgasm\w*|horny|naked|sex\w*|porn\w*|drunk|wasted)\b")


def problem(text: str, clean: bool = False, lyrics: bool = False) -> str | None:
    """Why this can't go on air, in words the RJ can say. None means it's fine."""
    if NEVER.search(text):
        return "That's one I won't put on the radio."
    if not lyrics and PICKING_ON.search(text):
        return "I don't do songs that pick on real people. Give me the situation instead and I'll keep the names out of it."
    if clean and STRONG.search(text):
        return "Clean mode is on, so I can't use that."
    if lyrics and (found := find_artist(text)) and found[0][0].isupper():
        return f"The lyrics mention {found[0]}."
    return None
