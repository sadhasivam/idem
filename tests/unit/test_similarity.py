"""Known-answer, differential and property tests for idem.similarity."""

from __future__ import annotations

import difflib
import random

import pytest

from idem import similarity as s
from idem.errors import InputTypeError


@pytest.mark.parametrize(
    ("a", "b", "d"),
    [
        ("kitten", "sitting", 3),
        ("flaw", "lawn", 2),
        ("", "abc", 3),
        ("", "", 0),
        ("WALMART", "WALMATR", 2),
        ("é", "e", 1),
    ],
)
def test_levenshtein_known(a: str, b: str, d: int) -> None:
    assert s.levenshtein(a, b) == d == s.levenshtein(b, a)


def test_levenshtein_cutoff_sentinel() -> None:
    assert s.levenshtein("kitten", "sitting", max_distance=2) == 3
    assert s.levenshtein("kitten", "sitting", max_distance=3) == 3
    assert s.levenshtein("a" * 50, "b", max_distance=5) == 6
    with pytest.raises(ValueError, match="max_distance"):
        s.levenshtein("a", "b", max_distance=-1)


def test_damerau_vs_osa_distinguished() -> None:
    assert s.damerau_levenshtein("CA", "ABC") == 2
    assert s.osa_distance("CA", "ABC") == 3
    assert s.damerau_levenshtein("WALMART", "WALMATR") == 1 == s.osa_distance("WALMART", "WALMATR")


@pytest.mark.parametrize(
    ("a", "b", "j", "jw"),
    [
        ("MARTHA", "MARHTA", 0.9444, 0.9611),
        ("DIXON", "DICKSONX", 0.7667, 0.8133),
        ("DWAYNE", "DUANE", 0.8222, 0.84),
    ],
)
def test_jaro_winkler_published(a: str, b: str, j: float, jw: float) -> None:
    assert s.jaro(a, b) == pytest.approx(j, abs=1e-4)
    assert s.jaro_winkler(a, b) == pytest.approx(jw, abs=1e-4)


def test_reference_ui_values() -> None:
    assert s.levenshtein_similarity("WALMART", "WALMATR") == pytest.approx(5 / 7)
    assert s.damerau_levenshtein_similarity("WALMART", "WALMATR") == pytest.approx(6 / 7)
    assert s.jaro("WALMART", "WALMATR") == pytest.approx(0.9524, abs=1e-4)
    assert s.jaro_winkler("WALMART", "WALMATR") == pytest.approx(0.9714, abs=1e-4)
    assert s.exact("WALMART", "WALMATR") == 0.0


def test_jaro_winkler_parameter_bounds() -> None:
    with pytest.raises(ValueError, match="prefix_weight"):
        s.jaro_winkler("a", "a", prefix_weight=0.3)


def test_hamming() -> None:
    assert s.hamming("karolin", "kathrin") == 3
    with pytest.raises(ValueError, match="equal length"):
        s.hamming("a", "ab")


def test_lcs() -> None:
    assert s.lcs_subsequence_length("ABCBDAB", "BDCABA") == 4
    assert s.lcs_substring_length("ABABC", "BABCA") == 4
    assert s.lcs_substring_similarity("", "") == 1.0


def test_ratcliff_matches_difflib() -> None:
    rng = random.Random(7)
    for _ in range(2000):
        a = "".join(rng.choice("abc d") for _ in range(rng.randint(0, 15)))
        b = "".join(rng.choice("abd c") for _ in range(rng.randint(0, 15)))
        assert s.ratcliff_obershelp(a, b) == pytest.approx(
            difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
        )


def test_token_measures() -> None:
    assert s.jaccard("a b c", "b c d") == pytest.approx(2 / 4)
    assert s.jaccard("a a b", "a b", multiset=True) == pytest.approx(2 / 3)
    assert s.sorensen_dice("a b c", "b c d") == pytest.approx(4 / 6)
    assert s.overlap_coefficient("a b", "a b c d") == 1.0
    assert s.cosine("a a b", "a b") == pytest.approx(3 / (5**0.5 * 2**0.5))
    assert s.tversky("a b c", "a", alpha=1, beta=0) != s.tversky("a", "a b c", alpha=1, beta=0)
    assert s.tversky("a b c", "b c d", alpha=1, beta=1) == pytest.approx(
        s.jaccard("a b c", "b c d")
    )
    assert s.token_sort_ratio("ACME CORP", "CORP ACME") == 1.0
    assert s.token_set_ratio("ACME CORP INTERNATIONAL", "ACME CORP") == 1.0
    assert s.partial_ratio("ACME", "THE ACME CORP") == 1.0


@pytest.mark.parametrize(
    "fn",
    [
        s.jaccard,
        s.sorensen_dice,
        s.overlap_coefficient,
        s.cosine,
        s.token_set_ratio,
        s.jaro,
        s.levenshtein_similarity,
        s.ngram_similarity,
        s.ratcliff_obershelp,
    ],
)
def test_empty_semantics(fn) -> None:  # type: ignore[no-untyped-def]
    assert fn("", "") == 1.0
    assert fn("", "x y") == 0.0


@pytest.mark.parametrize("fn", [s.levenshtein, s.jaro, s.jaccard, s.exact])
def test_none_rejected(fn) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(InputTypeError):
        fn(None, "a")


@pytest.mark.parametrize(
    "fn",
    [
        s.jaro,
        s.jaro_winkler,
        s.levenshtein_similarity,
        s.damerau_levenshtein_similarity,
        s.jaccard,
        s.cosine,
        s.ngram_similarity,
    ],
)
def test_symmetric_and_bounded(fn) -> None:  # type: ignore[no-untyped-def]
    rng = random.Random(3)
    for _ in range(200):
        a = "".join(rng.choice("ab c") for _ in range(rng.randint(0, 8)))
        b = "".join(rng.choice("abc ") for _ in range(rng.randint(0, 8)))
        assert 0.0 <= fn(a, b) <= 1.0
        assert fn(a, b) == pytest.approx(fn(b, a))


def test_ratcliff_is_not_assumed_symmetric() -> None:
    a, b = "abcd", "bcda"
    assert 0.0 <= s.ratcliff_obershelp(a, b) <= 1.0 and 0.0 <= s.ratcliff_obershelp(b, a) <= 1.0
    found = any(
        s.ratcliff_obershelp(x, y) != s.ratcliff_obershelp(y, x)
        for x, y in [
            ("abxcd", "abcd"),
            ("tide", "diet"),
            ("qabxcd", "abycdf"),
            ("ab cd", "cd ab x"),
        ]
    )
    assert found  # documented asymmetry (registry marks symmetric=False)


def test_ngram_and_unicode() -> None:
    assert s.ngram_similarity("night", "nacht") == pytest.approx(0.5)
    assert s.levenshtein("\U0001f600a", "a") == 1  # astral code point counts once


def test_length_limit() -> None:
    with pytest.raises(ValueError, match="longer than"):
        s.levenshtein("a" * 10_001, "a")
