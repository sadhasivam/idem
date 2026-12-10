"""American Soundex (as used by the US National Archives).

Rules: keep the first letter; map B F P V→1, C G J K Q S X Z→2, D T→3, L→4, M N→5,
R→6; vowels (A E I O U Y) separate equal codes; H and W do not separate; drop
repeats of the same code (including a repeat of the first letter's code); pad
with zeros / truncate to 4 characters. No letters -> ``""``.
"""

from __future__ import annotations

from idem.errors import InputTypeError

_CODES = {
    **dict.fromkeys("BFPV", "1"),
    **dict.fromkeys("CGJKQSXZ", "2"),
    **dict.fromkeys("DT", "3"),
    "L": "4",
    **dict.fromkeys("MN", "5"),
    "R": "6",
    **dict.fromkeys("AEIOUY", "0"),
}


def soundex(name: str) -> str:
    if not isinstance(name, str):
        raise InputTypeError("soundex input must be str")
    letters = [c for c in name.upper() if "A" <= c <= "Z"]
    if not letters:
        return ""
    out = [letters[0]]
    last = _CODES.get(letters[0], "")
    for ch in letters[1:]:
        if ch in "HW":
            continue
        code = _CODES[ch]
        if code == "0":
            last = "0"
            continue
        if code != last:
            out.append(code)
        last = code
    return ("".join(out) + "000")[:4]
