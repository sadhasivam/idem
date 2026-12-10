"""US lexical normalization: upper case, safe punctuation, tokenization.

* Upper-cases with Python's Unicode case mapping (no transliteration).
* Treats ``#`` as its own token (``APT#4`` -> ``APT # 4``).
* Removes trailing periods (``ST.`` -> ``ST``) and periods inside letter-only
  initialisms (``N.E.`` -> ``NE``, ``P.O.`` -> ``PO``). Periods inside other
  tokens (``1.5``) are preserved.
* Drops tokens made only of dashes. Hyphens inside tokens, slashes (fractions),
  apostrophes and ampersands are preserved.
* Commas separate segments within one address line.
"""

from __future__ import annotations

import re

_INITIALISM = re.compile(r"[^\W\d_](?:\.[^\W\d_])+\.?")
_DASHES = frozenset("-\u2010\u2011\u2012\u2013\u2014")


def lex(text: str) -> tuple[tuple[str, ...], bool]:
    """Return upper-cased tokens and whether any punctuation was removed."""
    removed = False
    out: list[str] = []
    for token in text.upper().replace("#", " # ").split():
        if all(ch in _DASHES for ch in token):
            removed = True
            continue
        new = token.replace(".", "") if _INITIALISM.fullmatch(token) else token
        new = new.rstrip(".")
        if new != token:
            removed = True
        if new:
            out.append(new)
    return tuple(out), removed


def segments(line: str) -> list[tuple[tuple[str, ...], bool]]:
    """Split a line on commas and lex each non-empty segment."""
    result = []
    for part in line.split(","):
        tokens, removed = lex(part)
        if tokens:
            result.append((tokens, removed))
        elif part.strip():
            result.append(((), True))
    return result


def normalize_line(line: str) -> tuple[str, bool]:
    parts = segments(line)
    removed = any(r for _, r in parts)
    return ", ".join(" ".join(t) for t, _ in parts if t), removed


def normalize_text(text: str) -> tuple[str, bool]:
    tokens, removed = lex(text.replace(",", " "))
    return " ".join(tokens), removed or ("," in text)
