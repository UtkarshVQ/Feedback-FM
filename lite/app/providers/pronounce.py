"""How English words sound, written in the signs the Kokoro voice was taught with.

Nearly every word is in the dictionary (assets/speech). The rest are endings of known words, letters read out, or a guess from the spelling.
"""

import gzip
import json
import re
from functools import lru_cache

from ..places import ASSETS

SPEECH = ASSETS / "speech"
TOKEN = re.compile(r"[Ll]o-fi|[$£€]?\d[\d,]*(?:\.\d+)?(?:st|nd|rd|th|s|%)?|[^\W\d_]+(?:'[^\W\d_]+)*'?|[;:,.!?—…]|[&%+@]|-")
VOWELS = "AIOQWYaiuæɑɒɔəɛɜɪʊʌᵻɐ"
SIGNS = {"&": "and", "%": "percent", "+": "plus", "@": "at"}
SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDINAL = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
MONEY = {"$": ("dollar", "cent"), "£": ("pound", "penny"), "€": ("euro", "cent")}
# For words nobody has written down: the longest spelling that fits comes first
SPELT = [("tion", "ʃən"), ("sion", "ʒən"), ("ough", "O"), ("eigh", "A"), ("igh", "I"), ("tch", "ʧ"), ("dge", "ʤ"), ("sch", "sk"), ("qu", "kw"), ("ck", "k"), ("ch", "ʧ"), ("sh", "ʃ"), ("th", "θ"),
         ("ph", "f"), ("wh", "w"), ("gh", "ɡ"), ("ng", "ŋ"), ("kn", "n"), ("wr", "ɹ"), ("ee", "i"), ("ea", "i"), ("oo", "u"), ("ou", "W"), ("ow", "O"), ("oa", "O"), ("oi", "Y"), ("oy", "Y"), ("ai", "A"), ("ay", "A"),
         ("ei", "A"), ("ey", "i"), ("ie", "i"), ("au", "ɔ"), ("aw", "ɔ"), ("ue", "u"), ("ew", "u"), ("ar", "ɑɹ"), ("er", "əɹ"), ("ir", "əɹ"), ("or", "ɔɹ"), ("ur", "əɹ")]
LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", ["æ", "b", "k", "d", "ɛ", "f", "ɡ", "h", "ɪ", "ʤ", "k", "l", "m", "n", "ɑ", "p", "k", "ɹ", "s", "t", "ʌ", "v", "w", "ks", "i", "z"], strict=True))
LONG = {"a": "A", "e": "i", "i": "I", "o": "O", "u": "u"}


# Words this radio says that aren't in the dictionary
OURS = {"lofi": "lˌOfˈI", "lo-fi": "lˌOfˈI", "amapiano": "ˌɑməpiˈɑnO", "shoegaze": "ʃˈuɡˌAz"}


def number(n: int) -> list[str]:
    """A whole number in words."""
    if n < 20:
        return [SMALL[n]]
    if n < 100:
        return [TENS[n // 10], *(number(n % 10) if n % 10 else [])]
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            rest = n % size
            return [*number(n // size), name, *(["and"] if 0 < rest < 100 else []), *(number(rest) if rest else [])]
    raise AssertionError


def _figures(token: str) -> list[str]:
    """$5, 1994, 3rd, 80s, 128 and 0.5, in words."""
    money, end = MONEY.get(token[0]), re.search(r"(st|nd|rd|th|s|%)$", token)
    whole, _, part = re.sub(r"[^\d.]", "", token).partition(".")
    whole = whole[:12]
    n, end = int(whole or 0), end[0] if end else ""
    if end in ("st", "nd", "rd", "th"):
        words = number(n)
        words[-1] = ORDINAL.get(words[-1]) or (words[-1][:-1] + "ieth" if words[-1].endswith("y") else words[-1] + "th")
        return words
    if not part and not money and "," not in token and len(whole) == 4 and 1100 <= n < 2100 and not 2000 <= n < 2010:  # a year
        words = [*number(n // 100), *(["hundred"] if n % 100 == 0 else ["oh", *number(n % 100)] if n % 100 < 10 else number(n % 100))]
    else:
        words = number(n)
    if end == "s":
        words[-1] = words[-1][:-1] + "ies" if words[-1].endswith("y") else words[-1] + "s"
    if money:
        words.append(money[0] + ("s" if n != 1 else ""))
        if part.strip("0"):
            words += ["and", *number(int(part[:2].ljust(2, "0")))]
    elif part:
        words += ["point", *(SMALL[int(d)] for d in part)]
    return words + (["percent"] if end == "%" else [])


class Accent:
    def __init__(self, british: bool):
        self.british = british
        words = json.loads(gzip.decompress((SPEECH / f"{'gb' if british else 'us'}.json.gz").read_bytes()))
        self.words = {**{k.lower(): v for k, v in words.items()}, **words, **OURS}  # as written if there is one, or else in small letters

    def _known(self, word: str) -> str | None:
        return self.words.get(word) or self.words.get(word.lower())

    def _letters(self, word: str) -> str:
        said = "".join(self.words.get(c.upper(), "") for c in word).replace("ˌ", "").replace("ˈ", "ˌ")
        return "ˈ".join(said.rsplit("ˌ", 1))

    def _ending(self, word: str) -> str | None:
        """-s, -ed and -ing on a word that is known."""
        weak = "ɪ" if self.british else "ᵻ"
        for end, stems in (("'s", [word[:-2]]), ("s'", [word[:-1], word[:-2]]), ("in'", [word[:-1] + "g"]), ("ies", [word[:-3] + "y"]), ("es", [word[:-2]]), ("s", [word[:-1]]), ("ied", [word[:-3] + "y"]), ("ed", [word[:-2], word[:-1], word[:-3]]),
                           ("ing", [word[:-3], word[:-3] + "e", word[:-4]])):
            if not word.lower().endswith(end) or len(word) < len(end) + 2:
                continue
            for stem in stems:
                sound = self._known(stem) or (self._ending(stem) if end == "in'" else None)
                if not sound:
                    continue
                if end == "in'":
                    return sound[:-1] + "n"
                if end == "ing":
                    return sound + "ɪŋ"
                if end in ("ed", "ied"):
                    return sound + (f"{weak}d" if sound[-1] in "td" else "t" if sound[-1] in "pkfθʃsʧ" else "d")
                if end == "s'" and sound[-1] in "sz":
                    return sound
                return sound + (f"{weak}z" if sound[-1] in "szʃʒʧʤ" else "s" if sound[-1] in "ptkfθ" else "z")
        return None

    def _guess(self, word: str) -> str:
        """From the spelling: rough, but a listener would follow it."""
        word, out, i = re.sub(r"([^aeiou])\1", r"\1", re.sub(r"[^a-z]", "", word.lower())), [], 0
        while i < len(word):
            if m := next(((s, p) for s, p in SPELT if word.startswith(s, i)), None):
                out.append(m[1])
                i += len(m[0])
                continue
            c, after = word[i], word[i + 1:]
            if c == "e" and not after and len(word) > 2:
                pass  # silent
            elif c in LONG and re.fullmatch(r"[^aeiouwxy]e", after) or c in "aeo" and not after:
                out.append({"a": "ə", "o": "O"}.get(c, LONG[c]) if not after else LONG[c])
            elif c == "c" and after[:1] in tuple("eiy"):
                out.append("s")
            elif c == "y" and i == 0:
                out.append("j")
            else:
                out.append(LETTERS[c])
            i += 1
        sound = "".join(out)
        first = next((i for i, c in enumerate(sound) if c in VOWELS), None)
        return sound if first is None else sound[:first] + "ˈ" + sound[first:]

    def word(self, word: str) -> str:
        shout = len(word) > 1 and word.isupper()
        if shout and word not in self.words and (len(word) <= 3 or not re.search("[AEIOUY]", word)) and word.lower() not in ("the", "and", "you", "for", "not", "all", "but"):
            return self._letters(word)
        return self._known(word) or self._ending(word) or (self.word(word[:-1]) if word.endswith("'") else "") or ("".join(self.word(w) for w in word.split("'") if w) if "'" in word else "") or self._guess(word)


@lru_cache(2)
def accent(british: bool) -> Accent:
    return Accent(british)


def sounds(text: str, british: bool = False) -> str:
    """A text as Kokoro reads it."""
    voice, text = accent(british), text.replace("’", "'").replace("‘", "'").replace("–", "—").replace("...", "…")
    tokens: list[str] = []
    for token in TOKEN.findall(text):
        tokens += [SIGNS[token]] if token in SIGNS else _figures(token) if any(c.isdigit() for c in token) else [] if token == "-" else [token]
    out = ""
    for i, token in enumerate(tokens):
        if not token[0].isalpha():
            out = out.rstrip() + token + " "
            continue
        after = voice.word(tokens[i + 1]) if i + 1 < len(tokens) and tokens[i + 1][0].isalpha() else ""
        vowel = after.lstrip("ˈˌ")[:1] in tuple(VOWELS)
        small = {"a": "ɐ", "an": "ɐn", "the": "ði" if vowel else "ðə", "to": "tʊ" if vowel else "tə" if after else None, "i": "ˌI"}.get(token.lower())
        out += (small or voice.word(token)) + " "
    return out.strip()
