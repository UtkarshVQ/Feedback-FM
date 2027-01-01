"""The language songs are sung in. English unless the listener asks for another.

It is a setting of its own, not one more wish about the writing, so that there is always a way back.
"""

import re

CODES = {  # what the music model calls them
    "Arabic": "ar", "Bengali": "bn", "Bulgarian": "bg", "Cantonese": "yue", "Catalan": "ca", "Croatian": "hr", "Czech": "cs", "Danish": "da", "Dutch": "nl", "Finnish": "fi", "French": "fr",
    "German": "de", "Greek": "el", "Haitian Creole": "ht", "Hebrew": "he", "Hindi": "hi", "Hungarian": "hu", "Icelandic": "is", "Indonesian": "id", "Italian": "it", "Japanese": "ja",
    "Korean": "ko", "Latin": "la", "Lithuanian": "lt", "Malay": "ms", "Mandarin": "zh", "Nepali": "ne", "Norwegian": "no", "Persian": "fa", "Polish": "pl", "Portuguese": "pt", "Punjabi": "pa",
    "Romanian": "ro", "Russian": "ru", "Serbian": "sr", "Slovak": "sk", "Spanish": "es", "Swahili": "sw", "Swedish": "sv", "Tagalog": "tl", "Tamil": "ta", "Telugu": "te", "Thai": "th",
    "Turkish": "tr", "Ukrainian": "uk", "Urdu": "ur", "Vietnamese": "vi"}
ALSO = {"Hinglish": "Hindi", "Chinese": "Mandarin", "Farsi": "Persian", "Filipino": "Tagalog", "Bangla": "Bengali"}
TEXTED = {"Hindi", "Urdu", "Punjabi", "Bengali", "Nepali", "Tamil", "Telugu"}  # people write these in Latin letters all day, and so can more of them sing along
_KNOWN = {n.lower(): n for n in CODES} | {k.lower(): v for k, v in ALSO.items()} | {"english": ""}
_NAME = "(?P<name>" + "|".join(sorted(map(re.escape, _KNOWN), key=len, reverse=True)) + r")\b"
_PLAIN = _NAME.replace("?P<name>", "")
_SUNG = r"(?:lyrics?|songs?|words|verses?|vocals|singing|singers?|rap|music|tracks?)"
_OTHER = r"(?! (?:house|touch|horns?|guitars?|accent|disco|style|pop|trap|drill|breakfast))"  # "french house" is no language
_ONLY = re.compile(rf"(?i)^\W*(?:only |all |sung |written |lyrics |words )*(?:in )?{_NAME}(?: {_SUNG})?(?: only| please)*\W*$")
_NOT = re.compile(rf"(?i)\b(?:no|not|stop|without|don't|dont|do not|quit|enough|less|instead of|rather than|never|from)\b(?: (?:more|any|of|the|all|with|giving|give|me|playing|play|making|make|singing|sing|using|use|in|want|these|those|this))* {_NAME}")
_WANT = re.compile(rf"(?i)\b(?:in|to|into) {_PLAIN}{_OTHER}|\b{_PLAIN} (?:{_SUNG}|instead|please|now|only|again|from now)\b")
_ASKING = re.compile(r"(?i)^\W*(?:why|what|what's|how|who|when|did|do|does|is|are|was)\b")
_ABOUT = re.compile(r"(?i)\b(?:about|speak\w*|learn\w*|talk\w*|say|called|accent)\b")


def named(name: str) -> str:
    """Our word for a language. English is "": it's what songs are in anyway."""
    name = " ".join(re.findall(r"[^\W\d_]+", name))[:24]
    return _KNOWN.get(name.lower(), "" if name.lower() in ("any", "none", "default") else name.capitalize())


def only_a_language(wish: str) -> str | None:
    """"hindi" or "lyrics in Hindi only": a wish that is about the language and nothing else."""
    m = _ONLY.match(wish)
    return _KNOWN[m["name"].lower()] if m else None


def asked_for(text: str, current: str = "") -> str | None:
    """The language a message clearly asks for, or None. "Stop the Hindi" means English again."""
    text = " ".join(text.replace("\u2019", "'").split())
    if _ASKING.match(text) or _ABOUT.search(text):
        return None
    unwanted = {_KNOWN[m["name"].lower()] for m in _NOT.finditer(text)}
    wanted = [n for m in _WANT.finditer(text) if (n := _KNOWN[(m[1] or m[2]).lower()]) not in unwanted]
    return wanted[-1] if wanted else "" if current and current in unwanted else None


def code(language: str) -> str:
    return CODES.get(language, "unknown") if language else "en"


def without(text: str) -> str:
    """The message with what it says about the language taken out, for whoever reads the rest."""
    return " ".join(re.sub(rf"(?i)\b(?:in |to |into )?{_PLAIN}(?: {_SUNG})?", " ", text).split())
