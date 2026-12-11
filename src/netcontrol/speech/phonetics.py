"""Making text survive being heard once, over a handheld speaker, in a room.

Everything here is about the difference between text a person reads and text a
person copies by ear.
"""

from __future__ import annotations

import re

ALPHABET: dict[str, str] = {
    "A": "Alfa", "B": "Bravo", "C": "Charlie", "D": "Delta", "E": "Echo",
    "F": "Foxtrot", "G": "Golf", "H": "Hotel", "I": "India", "J": "Juliett",
    "K": "Kilo", "L": "Lima", "M": "Mike", "N": "November", "O": "Oscar",
    "P": "Papa", "Q": "Quebec", "R": "Romeo", "S": "Sierra", "T": "Tango",
    "U": "Uniform", "V": "Victor", "W": "Whiskey", "X": "Xray", "Y": "Yankee",
    "Z": "Zulu",
}

DIGITS: dict[str, str] = {
    "0": "Zero", "1": "One", "2": "Two", "3": "Three", "4": "Four",
    "5": "Five", "6": "Six", "7": "Seven", "8": "Eight", "9": "Niner",
}

PUNCTUATION: dict[str, str] = {
    "-": "Dash", "_": "Underscore", "/": "Slash", ".": "Point",
    "{": "Open brace", "}": "Close brace", "@": "At", "+": "Plus",
    ":": "Colon", "#": "Hash",
}

_TOKEN = re.compile(r"[A-Za-z0-9{}_\-/]+")


def spell(text: str) -> str:
    """Spell a string out phonetically, character by character."""
    parts: list[str] = []
    for ch in text:
        upper = ch.upper()
        if upper in ALPHABET:
            parts.append(ALPHABET[upper])
        elif upper in DIGITS:
            parts.append(DIGITS[upper])
        elif ch in PUNCTUATION:
            parts.append(PUNCTUATION[ch])
        elif ch.isspace():
            parts.append("Space")
        else:
            parts.append(ch)
    return ", ".join(parts)


def say_number(value: int | str) -> str:
    """Read digits one at a time, which is how numbers are passed on a net."""
    return " ".join(DIGITS.get(ch, ch) for ch in str(value))


def needs_spelling(token: str) -> bool:
    """Would a listener get this wrong if it were only spoken once?"""
    if len(token) < 3:
        return False
    has_digit = any(c.isdigit() for c in token)
    has_alpha = any(c.isalpha() for c in token)
    # A capital at the start of a sentence is ordinary. A capital in the middle
    # of a word is not, so only internal case changes count.
    internal_caps = any(c.isupper() for c in token[1:]) and any(
        c.islower() for c in token
    )
    odd_chars = any(c in "{}_-/" for c in token)

    if has_digit and has_alpha:
        return True
    if internal_caps:
        return True
    if odd_chars and has_alpha and len(token) > 4:
        return True
    if has_alpha and token.isupper() and len(token) >= 3 and not _is_word(token):
        return True
    return False


_COMMON_UPPER = {
    "AND", "THE", "FOR", "NET", "ALL", "YES", "NOT", "OUT", "OVER", "THIS",
    "CQ", "SOS", "OK", "GMRS", "MURS", "FCC", "USA",
}


def _is_word(token: str) -> bool:
    return token.upper() in _COMMON_UPPER


def readable(text: str) -> str:
    """Add 'I spell' plus a phonetic spelling after anything hard to copy."""

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if not needs_spelling(token):
            return token
        return f"{token}. I spell. {spell(token)}."

    spoken = _TOKEN.sub(replace, text)
    # The inserted full stop can land next to punctuation that was already
    # there. A synthesizer reads ".," as a stumble, so tidy it up.
    return re.sub(r"\.\s*([.,;:!?])", r"\1", spoken)


def callsign_spoken(callsign: str) -> str:
    """A call sign is always spelled. Nobody copies one by sound alone."""
    if not callsign:
        return ""
    return spell(callsign)


def estimate_seconds(text: str, words_per_minute: int = 150) -> float:
    """Roughly how long this will take to say."""
    words = max(1, len(text.split()))
    return words / max(1, words_per_minute) * 60.0
