"""NYSIIS (New York State Identification and Intelligence System; Taft, 1970), original rules.

Steps (ASCII letters A–Z only; everything else is ignored, never transliterated):

1. Uppercase. Transcode the start: MAC→MCC, KN→NN, K→C, PH/PF→FF, SCH→SSS.
2. Transcode the end: EE/IE→Y, DT/RT/RD/NT/ND→D.
3. The key starts with the first letter. Each following letter is translated and appended unless
   it repeats the last key letter: EV→AF; vowels→A; Q→G; Z→S; M→N; KN→N; K→C; SCH→SSS; PH→FF.
   H is dropped when the previous or next letter is not a vowel, otherwise kept. W is dropped
   after a vowel, otherwise kept. A dropped letter would only repeat the previous key letter.
4. Trailing S is removed; trailing AY becomes Y; a trailing A is removed.
5. The key is truncated to six letters.

Single output code, no alternates. Known differences: other NYSIIS variants (modified or "true"
NYSIIS) produce different codes; this module implements the original rules only.
"""

from __future__ import annotations

from idem.errors import InputTypeError

_VOWELS = frozenset("AEIOU")
_MAX = 6


def nysiis(word: str) -> str:
    if not isinstance(word, str):
        raise InputTypeError("NYSIIS input must be str")
    s = "".join(c for c in word.upper() if "A" <= c <= "Z")
    if not s:
        return ""
    for old, new in (
        ("MAC", "MCC"),
        ("KN", "NN"),
        ("K", "C"),
        ("PH", "FF"),
        ("PF", "FF"),
        ("SCH", "SSS"),
    ):
        if s.startswith(old):
            s = new + s[len(old) :]
            break
    for old, new in (
        ("EE", "Y"),
        ("IE", "Y"),
        ("DT", "D"),
        ("RT", "D"),
        ("RD", "D"),
        ("NT", "D"),
        ("ND", "D"),
    ):
        if s.endswith(old):
            s = s[: -len(old)] + new
            break
    key = [s[0]]
    i = 1
    while i < len(s):
        out, step = _translate(s, i)
        for ch in out:
            if ch != key[-1]:
                key.append(ch)
        i += step
    code = "".join(key)
    if code.endswith("S"):
        code = code[:-1]
    if code.endswith("AY"):
        code = code[:-2] + "Y"
    if code.endswith("A"):
        code = code[:-1]
    return code[:_MAX]


def _translate(s: str, i: int) -> tuple[str, int]:
    """Output letters and the number of input letters consumed at position ``i``."""
    if s.startswith("EV", i):
        return "AF", 2
    c = s[i]
    if c in _VOWELS:
        return "A", 1
    if c == "Q":
        return "G", 1
    if c == "Z":
        return "S", 1
    if c == "M":
        return "N", 1
    if s.startswith("KN", i):
        return "N", 2
    if c == "K":
        return "C", 1
    if s.startswith("SCH", i):
        return "SSS", 3
    if s.startswith("PH", i):
        return "FF", 2
    prev = s[i - 1] if i > 0 else ""
    nxt = s[i + 1] if i + 1 < len(s) else ""
    if c == "H":
        # H is replaced by the previous key letter, which is already in the key, so it adds nothing.
        if (prev not in _VOWELS) or (nxt not in _VOWELS):
            return "", 1
        return "H", 1
    if c == "W":
        # After a vowel, W is replaced by the previous key letter (already in the key): dropped.
        return ("", 1) if prev in _VOWELS else ("W", 1)
    return c, 1
