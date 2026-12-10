"""Original Metaphone (Lawrence Philips, 1990), following the published rule list.

Implemented rules (applied left to right on upper-cased ASCII letters):

1. Skip duplicate adjacent letters, except C.
2. Initial KN, GN, PN, AE, WR: drop the first letter. Initial X -> S. Initial WH -> W.
3. B: silent after M at the end of the word.
4. C: X before IA or H (K in SCH); S before I, E, Y; otherwise K (in CK the K is then silent).
5. D: J before GE, GY, GI (the G is consumed); otherwise T.
6. G: silent before H when the H is not final and not before a vowel; silent before N or
   NED at the end; J before I, E, Y unless doubled (GG); otherwise K.
7. H: silent after a vowel when not before a vowel, and after C, G, P, S, T; otherwise H.
8. K: silent after C. PH -> F. Q -> K. V -> F. Z -> S.
9. S: X before H, IO, IA. T: X before IA, IO; 0 (zero) for TH; silent before CH.
10. W and Y: kept only before a vowel. X -> KS.
11. Vowels are kept only as the first letter.

``max_length`` truncates the code (``None`` = no limit). Not claimed to be identical to
any particular library implementation.
"""

from __future__ import annotations

from idem.errors import InputTypeError

_VOWELS = frozenset("AEIOU")
_FRONT = frozenset("EIY")


def metaphone(word: str, *, max_length: int | None = None) -> str:
    if not isinstance(word, str):
        raise InputTypeError("metaphone input must be str")
    if max_length is not None and (not isinstance(max_length, int) or max_length < 1):
        raise ValueError("max_length must be a positive int or None")
    w = "".join(c for c in word.upper() if "A" <= c <= "Z")
    if not w:
        return ""
    if w[:2] in ("KN", "GN", "PN", "AE", "WR"):
        w = w[1:]
    elif w[0] == "X":
        w = "S" + w[1:]
    elif w[:2] == "WH":
        w = "W" + w[2:]
    n = len(w)

    def at(i: int) -> str:
        return w[i] if 0 <= i < n else ""

    out: list[str] = []
    i = 0
    while i < n:
        c = w[i]
        prev, nxt, nxt2 = at(i - 1), at(i + 1), at(i + 2)
        if c == prev and c != "C":
            i += 1
            continue
        if c in _VOWELS:
            if i == 0:
                out.append(c)
        elif c == "B":
            if not (prev == "M" and i == n - 1):
                out.append("B")
        elif c == "C":
            if nxt == "I" and nxt2 == "A":
                out.append("X")
            elif nxt == "H":
                out.append("K" if prev == "S" else "X")
                i += 1
            elif nxt in _FRONT:
                out.append("S")
            else:
                out.append("K")
        elif c == "D":
            if nxt == "G" and nxt2 in _FRONT:
                out.append("J")
                i += 1
            else:
                out.append("T")
        elif c == "G":
            silent_gh = nxt == "H" and i + 2 < n and nxt2 not in _VOWELS
            silent_gn = (nxt == "N" and i + 2 == n) or (w[i + 1 : i + 4] == "NED" and i + 4 == n)
            if silent_gh or silent_gn:
                pass
            elif nxt in _FRONT and prev != "G":
                out.append("J")
            else:
                out.append("K")
        elif c == "H":
            if (prev in "CGPST" and prev) or (prev in _VOWELS and nxt not in _VOWELS):
                pass
            else:
                out.append("H")
        elif c == "K":
            if prev != "C":
                out.append("K")
        elif c == "P":
            if nxt == "H":
                out.append("F")
                i += 1
            else:
                out.append("P")
        elif c == "Q":
            out.append("K")
        elif c == "S":
            if nxt == "H":
                out.append("X")
                i += 1
            elif nxt == "I" and nxt2 in ("O", "A"):
                out.append("X")
            else:
                out.append("S")
        elif c == "T":
            if nxt == "I" and nxt2 in ("O", "A"):
                out.append("X")
            elif nxt == "H":
                out.append("0")
                i += 1
            elif nxt == "C" and nxt2 == "H":
                pass
            else:
                out.append("T")
        elif c == "V":
            out.append("F")
        elif c in "WY":
            if nxt in _VOWELS:
                out.append(c)
        elif c == "X":
            out.append("KS")
        elif c == "Z":
            out.append("S")
        else:  # F J L M N R
            out.append(c)
        i += 1
    code = "".join(out)
    return code[:max_length] if max_length is not None else code
