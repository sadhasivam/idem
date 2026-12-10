from __future__ import annotations

import pytest

from idem import text


def test_normalization_forms() -> None:
    decomposed = "Café"
    assert text.nfc(decomposed) == "Café"
    assert text.nfd("Café") == decomposed
    assert text.nfkc("ﬁ") == "fi"
    assert text.nfkd("²") == "2"
    assert text.unicode_normalize(decomposed, "NFC") == "Café"
    with pytest.raises(ValueError, match="form"):
        text.unicode_normalize("x", "NFX")  # type: ignore[arg-type]


def test_nfc_is_idempotent_and_lossless_for_composed() -> None:
    s = "Ñandú Straße"
    assert text.nfc(text.nfc(s)) == text.nfc(s) == s


def test_casefold() -> None:
    assert text.casefold("Straße") == "strasse"


def test_whitespace() -> None:
    assert text.collapse_whitespace("  a \t b  c\n") == "a b c"
    assert text.tokenize_whitespace(" a  b ") == ("a", "b")


def test_control_and_invisible() -> None:
    assert text.replace_control_characters("a\x00b\tc") == ("a b c", 2)
    assert text.remove_invisible_characters("﻿a​b") == ("ab", 2)
    # ZWJ is meaningful in several scripts and must be kept.
    assert text.remove_invisible_characters("a‍b") == ("a‍b", 0)


def test_strip_and_substitute() -> None:
    assert text.strip_characters("A.B,C", ".,") == "ABC"
    assert text.substitute_tokens(("STREET", "X"), {"STREET": "ST"}) == ("ST", "X")
