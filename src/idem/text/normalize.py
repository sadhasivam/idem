"""Text normalization primitives.

Semantics are defined on Unicode code points (not grapheme clusters).
Normalization forms follow UAX #15 as implemented by the running Python's
``unicodedata`` (``unicodedata.unidata_version`` identifies the Unicode version).
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping
from typing import Literal

NormalizationForm = Literal["NFC", "NFD", "NFKC", "NFKD"]

#: Characters removed by :func:`remove_invisible_characters`: zero width space,
#: word joiner and byte order mark. ZWJ/ZWNJ are *not* removed because they are
#: meaningful in several scripts.
INVISIBLE_CHARACTERS = frozenset({"​", "⁠", "﻿"})


def unicode_normalize(text: str, form: NormalizationForm = "NFC") -> str:
    if form not in ("NFC", "NFD", "NFKC", "NFKD"):
        raise ValueError("form must be one of NFC, NFD, NFKC, NFKD")
    return unicodedata.normalize(form, text)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def nfd(text: str) -> str:
    return unicodedata.normalize("NFD", text)


def nfkc(text: str) -> str:
    """Compatibility composition. Lossy (e.g. 'ﬁ' -> 'fi', '²' -> '2'); opt-in only."""
    return unicodedata.normalize("NFKC", text)


def nfkd(text: str) -> str:
    """Compatibility decomposition. Lossy; opt-in only."""
    return unicodedata.normalize("NFKD", text)


def casefold(text: str) -> str:
    """Unicode full case folding (``str.casefold``). Lossy; for comparison keys only."""
    return text.casefold()


def collapse_whitespace(text: str) -> str:
    """Trim and collapse runs of Unicode whitespace (``str.isspace``) to one space."""
    return " ".join(text.split())


def replace_control_characters(text: str, replacement: str = " ") -> tuple[str, int]:
    """Replace Unicode category Cc characters (incl. tab, CR, LF) with ``replacement``."""
    count = 0
    out = []
    for ch in text:
        if unicodedata.category(ch) == "Cc":
            out.append(replacement)
            count += 1
        else:
            out.append(ch)
    return "".join(out), count


def remove_invisible_characters(text: str) -> tuple[str, int]:
    """Remove :data:`INVISIBLE_CHARACTERS`; returns the text and the number removed."""
    count = sum(1 for ch in text if ch in INVISIBLE_CHARACTERS)
    if not count:
        return text, 0
    return "".join(ch for ch in text if ch not in INVISIBLE_CHARACTERS), count


def strip_characters(text: str, characters: Iterable[str]) -> str:
    """Remove every occurrence of the given single characters."""
    table = {ord(c): None for c in characters}
    return text.translate(table)


def tokenize_whitespace(text: str) -> tuple[str, ...]:
    """Split on Unicode whitespace; no empty tokens."""
    return tuple(text.split())


def substitute_tokens(tokens: Iterable[str], table: Mapping[str, str]) -> tuple[str, ...]:
    """Whole-token dictionary substitution. Context-free: callers decide where it applies."""
    return tuple(table.get(t, t) for t in tokens)


def fold_diacritics(text: str) -> str:
    """Remove combining marks (NFD, drop category Mn, NFC). Lossy; opt-in only.

    Letters without a decomposition are unchanged (e.g. ``ø``, ``ß``, ``đ``, ``ł``).
    Never applied to canonical identity implicitly.
    """
    decomposed = unicodedata.normalize("NFD", text)
    return unicodedata.normalize(
        "NFC", "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    )


#: Boundary markers used by :func:`char_ngrams` when ``pad=True``.
NGRAM_START = "\u0002"
NGRAM_END = "\u0003"


def char_ngrams(text: str, n: int = 2, *, pad: bool = True) -> tuple[str, ...]:
    """Character n-grams over code points, in order (a multiset).

    With ``pad`` the text is wrapped in ``n-1`` U+0002 / U+0003 markers so that
    leading and trailing characters participate equally. Empty text -> ``()``.
    """
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ValueError("n must be a positive int")
    if not text:
        return ()
    value = (NGRAM_START * (n - 1) + text + NGRAM_END * (n - 1)) if pad else text
    return tuple(value[i : i + n] for i in range(len(value) - n + 1))


def token_ngrams(tokens: Iterable[str], n: int = 2) -> tuple[tuple[str, ...], ...]:
    """Contiguous token n-grams, in order. Fewer than ``n`` tokens -> ``()``."""
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ValueError("n must be a positive int")
    items = tuple(tokens)
    return tuple(items[i : i + n] for i in range(len(items) - n + 1))
