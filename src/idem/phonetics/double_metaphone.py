"""Double Metaphone (Lawrence Philips, 2000): primary and alternate phonetic codes.

Implemented from the published rule set (English and common foreign-name rules). Only Latin
letters A–Z are read; other characters act as word separators. Non-ASCII letters are ignored,
never transliterated. Each word yields two codes:

* ``primary`` - the most likely pronunciation;
* ``alternate`` - a second pronunciation where the rules are ambiguous. It equals
  ``primary`` when the word is unambiguous; a rule with no alternate leaves it unchanged.

Both codes are truncated to ``max_length`` (default 4, the published default). Output is
deterministic; the empty string gives ``("", "")``.

Limits. Pronunciation rules are heuristics. Golden tests compare against an independent reference
implementation for a fixed corpus of names; agreement is evidence on that corpus, not a claim of
linguistic accuracy. Names from languages outside the rules' coverage may get a code that is not the
one a speaker would expect. Use it as a blocking or comparison signal, never as an identity.
"""

from __future__ import annotations

import re

from idem.errors import InputTypeError

_VOWELS = frozenset("AEIOUY")
_MAX_DEFAULT = 4


class _Encoder:
    __slots__ = ("alt", "current", "last", "length", "max_length", "primary", "s", "slavo")

    def __init__(self, word: str, max_length: int) -> None:
        self.s = word
        self.length = len(word)
        self.last = self.length - 1
        self.max_length = max_length
        self.primary: list[str] = []
        self.alt: list[str] = []
        self.current = 0
        self.slavo = any(x in word for x in ("W", "K", "CZ", "WITZ"))

    def at(self, index: int) -> str:
        return self.s[index] if 0 <= index < self.length else ""

    def starts(self, start: int, *options: str) -> bool:
        if start < 0:
            return False
        return any(self.s.startswith(option, start) for option in options)

    def vowel(self, index: int) -> bool:
        return self.at(index) in _VOWELS

    def add(self, main: str, alt: str | None = None) -> None:
        """Append ``main`` to the primary code and ``alt`` (default: ``main``) to the alternate.

        ``alt == " "`` means the rule has no alternate pronunciation: nothing is added to it.
        """
        self.primary.append(main)
        if alt is None:
            self.alt.append(main)
        elif alt != " ":
            self.alt.append(alt)

    def done(self) -> bool:
        return (
            len("".join(self.primary)) >= self.max_length
            and len("".join(self.alt)) >= self.max_length
        )

    def encode(self) -> tuple[str, str]:
        if self.starts(0, "GN", "KN", "PN", "WR", "PS"):
            self.current += 1
        if self.at(0) == "X":
            self.add("S")
            self.current += 1
        while self.current < self.length and not self.done():
            c = self.at(self.current)
            handler = _HANDLERS.get(c)
            if handler is None:
                self.current += 1
            else:
                handler(self)
        primary = "".join(self.primary)[: self.max_length]
        alt = "".join(self.alt)[: self.max_length]
        return primary, alt


def _vowel(e: _Encoder) -> None:
    if e.current == 0:
        e.add("A")
    e.current += 1


def _b(e: _Encoder) -> None:
    e.add("P")
    e.current += 2 if e.at(e.current + 1) == "B" else 1


def _c(e: _Encoder) -> None:
    i = e.current
    if (
        i > 1
        and not e.vowel(i - 2)
        and e.starts(i - 1, "ACH")
        and e.at(i + 2) != "I"
        and (e.at(i + 2) != "E" or e.starts(i - 2, "BACHER", "MACHER"))
    ):
        e.add("K")
        e.current += 2
        return
    if i == 0 and e.starts(i, "CAESAR"):
        e.add("S")
        e.current += 2
        return
    if e.starts(i, "CHIA"):
        e.add("K")
        e.current += 2
        return
    if e.starts(i, "CH"):
        if i > 0 and e.starts(i, "CHAE"):
            e.add("K", "X")
            e.current += 2
            return
        if (
            i == 0
            and (e.starts(i + 1, "HARAC", "HARIS") or e.starts(i + 1, "HOR", "HYM", "HIA", "HEM"))
            and not e.starts(0, "CHORE")
        ):
            e.add("K")
            e.current += 2
            return
        if (
            e.starts(0, "VAN ", "VON ")
            or e.starts(0, "SCH")
            or e.starts(i - 2, "ORCHES", "ARCHIT", "ORCHID")
            or e.starts(i + 2, "T", "S")
            or (
                (e.starts(i - 1, "A", "O", "U", "E") or i == 0)
                and (
                    e.starts(i + 2, "L", "R", "N", "M", "B", "H", "F", "V", "W", " ")
                    or i + 1 == e.last
                )
            )
        ):
            e.add("K")
        elif i > 0:
            if e.starts(0, "MC"):
                e.add("K")
            else:
                e.add("X", "K")
        else:
            e.add("X")
        e.current += 2
        return
    if e.starts(i, "CZ") and not e.starts(i - 2, "WICZ"):
        e.add("S", "X")
        e.current += 2
        return
    if e.starts(i + 1, "CIA"):
        e.add("X")
        e.current += 3
        return
    if e.starts(i, "CC") and not (i == 1 and e.at(0) == "M"):
        if e.starts(i + 2, "I", "E", "H") and not e.starts(i + 2, "HU"):
            if (i == 1 and e.at(i - 1) == "A") or e.starts(i - 1, "UCCEE", "UCCES"):
                e.add("KS")
            else:
                e.add("X")
            e.current += 3
        else:
            e.add("K")
            e.current += 2
        return
    if e.starts(i, "CK", "CG", "CQ"):
        e.add("K")
        e.current += 2
        return
    if e.starts(i, "CI", "CE", "CY"):
        if e.starts(i, "CIO", "CIE", "CIA"):
            e.add("S", "X")
        else:
            e.add("S")
        e.current += 2
        return
    e.add("K")
    if e.starts(i + 1, " C", " Q", " G"):
        e.current += 3
    elif e.starts(i + 1, "C", "K", "Q") and not e.starts(i + 1, "CE", "CI"):
        e.current += 2
    else:
        e.current += 1


def _d(e: _Encoder) -> None:
    i = e.current
    if e.starts(i, "DG"):
        if e.starts(i + 2, "I", "E", "Y"):
            e.add("J")
            e.current += 3
        else:
            e.add("TK")
            e.current += 2
        return
    if e.starts(i, "DT", "DD"):
        e.add("T")
        e.current += 2
        return
    e.add("T")
    e.current += 1


def _f(e: _Encoder) -> None:
    e.add("F")
    e.current += 2 if e.at(e.current + 1) == "F" else 1


def _g(e: _Encoder) -> None:
    i = e.current
    if e.at(i + 1) == "H":
        if i > 0 and not e.vowel(i - 1):
            e.add("K")
            e.current += 2
            return
        if i == 0:
            e.add("J" if e.at(i + 2) == "I" else "K")
            e.current += 2
            return
        if (
            (i > 1 and e.starts(i - 2, "B", "H", "D"))
            or (i > 2 and e.starts(i - 3, "B", "H", "D"))
            or (i > 3 and e.starts(i - 4, "B", "H"))
        ):
            e.current += 2  # silent (Parker's rule and refinements)
            return
        if i > 2 and e.at(i - 1) == "U" and e.starts(i - 3, "C", "G", "L", "R", "T"):
            e.add("F")
        elif i > 0 and e.at(i - 1) != "I":
            e.add("K")
        e.current += 2
        return
    if e.at(i + 1) == "N":
        if i == 1 and e.vowel(0) and not e.slavo:
            e.add("KN", "N")
        elif not e.starts(i + 2, "EY") and e.at(i + 1) != "Y" and not e.slavo:
            e.add("N", "KN")
        else:
            e.add("KN")
        e.current += 2
        return
    if e.starts(i + 1, "LI") and not e.slavo:
        e.add("KL", "L")
        e.current += 2
        return
    if i == 0 and (
        e.at(i + 1) == "Y"
        or e.starts(i + 1, "ES", "EP", "EB", "EL", "EY", "IB", "IL", "IN", "IE", "EI", "ER")
    ):
        e.add("K", "J")
        e.current += 2
        return
    if (
        (e.starts(i + 1, "ER") or e.at(i + 1) == "Y")
        and not e.starts(0, "DANGER", "RANGER", "MANGER")
        and not e.starts(i - 1, "E", "I")
        and not e.starts(i - 1, "RGY", "OGY")
    ):
        e.add("K", "J")
        e.current += 2
        return
    if e.starts(i + 1, "E", "I", "Y") or e.starts(i - 1, "AGGI", "OGGI"):
        if e.starts(0, "VAN ", "VON ") or e.starts(0, "SCH") or e.starts(i + 1, "ET"):
            e.add("K")
        elif e.starts(i + 1, "IER "):
            e.add("J")
        else:
            e.add("J", "K")
        e.current += 2
        return
    e.current += 2 if e.at(i + 1) == "G" else 1
    e.add("K")


def _h(e: _Encoder) -> None:
    i = e.current
    if (i == 0 or e.vowel(i - 1)) and e.vowel(i + 1):
        e.add("H")
        e.current += 2
    else:
        e.current += 1


def _j(e: _Encoder) -> None:
    i = e.current
    if e.starts(i, "JOSE") or e.starts(0, "SAN "):
        # "JOSE" as the whole word (length 4) or followed by a space: Spanish, pronounced H.
        if (i == 0 and (e.at(i + 4) == " " or e.length == 4)) or e.starts(0, "SAN "):
            e.add("H")
        else:
            e.add("J", "H")
        e.current += 1
        return
    if i == 0 and not e.starts(i, "JOSE"):
        e.add("J", "A")
    elif e.vowel(i - 1) and not e.slavo and e.at(i + 1) in ("A", "O"):
        e.add("J", "H")
    elif i == e.last:
        e.add("J", " ")
    elif not e.starts(i + 1, "L", "T", "K", "S", "N", "M", "B", "Z") and not e.starts(
        i - 1, "S", "K", "L"
    ):
        e.add("J")
    e.current += 2 if e.at(i + 1) == "J" else 1


def _k(e: _Encoder) -> None:
    e.add("K")
    e.current += 2 if e.at(e.current + 1) == "K" else 1


def _l(e: _Encoder) -> None:
    i = e.current
    if e.at(i + 1) == "L":
        if (i == e.last - 2 and e.starts(i - 1, "ILLO", "ILLA", "ALLE")) or (
            (e.starts(e.last - 1, "AS", "OS") or e.starts(e.last, "A", "O"))
            and e.starts(i - 1, "ALLE")
        ):
            e.add("L", " ")
            e.current += 2
            return
        e.current += 2
    else:
        e.current += 1
    e.add("L")


def _m(e: _Encoder) -> None:
    i = e.current
    e.add("M")
    if (e.starts(i - 1, "UMB") and (i + 1 == e.last or e.starts(i + 2, "ER"))) or e.at(
        i + 1
    ) == "M":
        e.current += 2
    else:
        e.current += 1


def _n(e: _Encoder) -> None:
    e.add("N")
    e.current += 2 if e.at(e.current + 1) == "N" else 1


def _p(e: _Encoder) -> None:
    i = e.current
    if e.at(i + 1) == "H":
        e.add("F")
        e.current += 2
        return
    e.add("P")
    e.current += 2 if e.starts(i + 1, "P", "B") else 1


def _q(e: _Encoder) -> None:
    e.add("K")
    e.current += 2 if e.at(e.current + 1) == "Q" else 1


def _r(e: _Encoder) -> None:
    i = e.current
    if i == e.last and not e.slavo and e.starts(i - 2, "IE") and not e.starts(i - 4, "ME", "MA"):
        e.add("", "R")
    else:
        e.add("R")
    e.current += 2 if e.at(i + 1) == "R" else 1


def _s(e: _Encoder) -> None:
    i = e.current
    if e.starts(i - 1, "ISL", "YSL"):
        e.current += 1
        return
    if i == 0 and e.starts(i, "SUGAR"):
        e.add("X", "S")
        e.current += 1
        return
    if e.starts(i, "SH"):
        e.add("S" if e.starts(i + 1, "HEIM", "HOEK", "HOLM", "HOLZ") else "X")
        e.current += 2
        return
    if e.starts(i, "SIO", "SIA") or e.starts(i, "SIAN"):
        if e.slavo:
            e.add("S")
        else:
            e.add("S", "X")
        e.current += 3
        return
    if (i == 0 and e.starts(i + 1, "M", "N", "L", "W")) or e.starts(i + 1, "Z"):
        e.add("S", "X")
        e.current += 2 if e.starts(i + 1, "Z") else 1
        return
    if e.starts(i, "SC"):
        if e.at(i + 2) == "H":
            if e.starts(i + 3, "OO", "ER", "EN", "UY", "ED", "EM"):
                if e.starts(i + 3, "ER", "EN"):
                    e.add("X", "SK")
                else:
                    e.add("SK")
            elif i == 0 and not e.vowel(3) and e.at(3) != "W":
                e.add("X", "S")
            else:
                e.add("X")
            e.current += 3
            return
        if e.starts(i + 2, "I", "E", "Y"):
            e.add("S")
        else:
            e.add("SK")
        e.current += 3
        return
    if i == e.last and e.starts(i - 2, "AI", "OI"):
        e.add("", "S")
    else:
        e.add("S")
    e.current += 2 if e.starts(i + 1, "S", "Z") else 1


def _t(e: _Encoder) -> None:
    i = e.current
    if e.starts(i, "TION"):
        e.add("X")
        e.current += 3
        return
    if e.starts(i, "TIA", "TCH"):
        e.add("X")
        e.current += 3
        return
    if e.starts(i, "TH", "TTH"):
        if e.starts(i + 2, "OM", "AM") or e.starts(0, "VAN ", "VON ") or e.starts(0, "SCH"):
            e.add("T")
        else:
            e.add("0", "T")
        e.current += 2
        return
    e.add("T")
    e.current += 2 if e.starts(i + 1, "T", "D") else 1


def _v(e: _Encoder) -> None:
    e.add("F")
    e.current += 2 if e.at(e.current + 1) == "V" else 1


def _w(e: _Encoder) -> None:
    i = e.current
    if e.starts(i, "WR"):
        e.add("R")
        e.current += 2
        return
    if i == 0 and (e.vowel(i + 1) or e.starts(i, "WH")):
        if e.vowel(i + 1):
            e.add("A", "F")
        else:
            e.add("A")
        e.current += 1
        return
    if (
        (i == e.last and e.vowel(i - 1))
        or e.starts(i - 1, "EWSKI", "EWSKY", "OWSKI", "OWSKY")
        or e.starts(0, "SCH")
    ):
        e.add("", "F")
        e.current += 1
        return
    if e.starts(i, "WICZ", "WITZ"):
        e.add("TS", "FX")
        e.current += 4
        return
    e.current += 1


def _x(e: _Encoder) -> None:
    i = e.current
    if not (i == e.last and (e.starts(i - 3, "IAU", "EAU") or e.starts(i - 2, "AU", "OU"))):
        e.add("KS")
    e.current += 2 if e.starts(i + 1, "C", "X") else 1


def _z(e: _Encoder) -> None:
    i = e.current
    if e.at(i + 1) == "H":
        e.add("J")
        e.current += 2
        return
    if e.starts(i + 1, "ZO", "ZI", "ZA") or (e.slavo and i > 0 and e.at(i - 1) != "T"):
        e.add("S", "TS")
    else:
        e.add("S")
    e.current += 2 if e.at(i + 1) == "Z" else 1


_HANDLERS = {
    "A": _vowel, "E": _vowel, "I": _vowel, "O": _vowel, "U": _vowel, "Y": _vowel,
    "B": _b, "C": _c, "D": _d, "F": _f, "G": _g, "H": _h, "J": _j, "K": _k, "L": _l,
    "M": _m, "N": _n, "P": _p, "Q": _q, "R": _r, "S": _s, "T": _t, "V": _v, "W": _w,
    "X": _x, "Z": _z,
}  # fmt: skip


def double_metaphone(word: str, *, max_length: int = _MAX_DEFAULT) -> tuple[str, str]:
    """Primary and alternate Double Metaphone codes for a word (ASCII letters A–Z)."""
    if not isinstance(word, str):
        raise InputTypeError("Double Metaphone input must be str")
    if isinstance(max_length, bool) or not isinstance(max_length, int) or not 1 <= max_length <= 32:
        raise ValueError("max_length must be an int between 1 and 32")
    # Runs of non-letters become one space: the published rules test spaces (e.g. "SAN ", "JOSE ").
    value = " ".join(re.findall(r"[A-Z]+", word.upper()))
    if not value:
        return "", ""
    return _Encoder(value, max_length).encode()
