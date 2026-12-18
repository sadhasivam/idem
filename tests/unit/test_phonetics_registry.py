from __future__ import annotations

import pytest

from idem import algorithms, text
from idem.errors import ConfigurationError
from idem.phonetics import metaphone, soundex


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("Robert", "R163"),
        ("Rupert", "R163"),
        ("Rubin", "R150"),
        ("Ashcraft", "A261"),
        ("Tymczak", "T522"),
        ("Pfister", "P236"),
        ("Honeyman", "H555"),
        ("", ""),
        ("123", ""),
        ("O'Hara", "O600"),
    ],
)
def test_soundex(name: str, code: str) -> None:
    assert soundex(name) == code


def test_metaphone_reference_sentence() -> None:
    words = ["The", "quick", "brown", "fox", "jumped", "over", "the", "lazy", "dogs"]
    assert [metaphone(w) for w in words] == [
        "0",
        "KK",
        "BRN",
        "FKS",
        "JMPT",
        "OFR",
        "0",
        "LS",
        "TKS",
    ]
    assert metaphone("howl") == "HL"
    assert metaphone("testing", max_length=4) == "TSTN"
    assert metaphone("Knight") == "NT"
    assert metaphone("") == ""


def test_text_additions() -> None:
    assert text.fold_diacritics("Ñandú Øre") == "Nandu Øre"
    assert text.char_ngrams("ab", 2) == ("\x02a", "ab", "b\x03")
    assert text.char_ngrams("abc", 2, pad=False) == ("ab", "bc")
    assert text.token_ngrams(["a", "b", "c"], 2) == (("a", "b"), ("b", "c"))


def test_registry_discovery() -> None:
    sims = algorithms.list(category="similarity")
    assert {s.short_id for s in sims} >= {
        "jaro_winkler",
        "levenshtein",
        "jaccard",
        "token_set_ratio",
    }
    assert all(
        s.score_range == (0.0, 1.0) and s.direction == "higher_is_more_similar" for s in sims
    )
    dists = algorithms.list(category="distance")
    assert all(s.direction == "lower_is_more_similar" and s.score_range is None for s in dists)
    assert algorithms.describe("jaro_winkler").id == "similarity.jaro_winkler"
    assert not algorithms.describe("tversky").symmetric


def test_registry_create_and_validation() -> None:
    jw = algorithms.create("jaro_winkler", prefix_weight=0.1)
    assert jw("MARTHA", "MARHTA") == pytest.approx(0.9611, abs=1e-4)
    with pytest.raises(KeyError, match="ambiguous"):
        algorithms.describe("levenshtein")
    with pytest.raises(KeyError, match="unknown"):
        algorithms.describe("soundex_x")
    with pytest.raises(ConfigurationError):
        algorithms.create("jaro_winkler", nope=1)
    with pytest.raises(ConfigurationError):
        algorithms.create("jaro_winkler", prefix_weight=1.0)
    with pytest.raises(ConfigurationError):
        algorithms.create("ngram", n="2")


def test_registry_metadata_matches_behaviour() -> None:
    """Declared range and symmetry hold on sample inputs."""
    samples = [
        ("ACME CORP", "ACME CORPORATION"),
        ("", ""),
        ("abc", ""),
        ("JOHN SMITH", "SMITH JOHN"),
    ]
    for spec in algorithms.list(category="similarity"):
        if spec.fitted:
            continue  # needs a fitted corpus model; covered in test_probabilistic.py
        fn = algorithms.create(spec.id)
        for a, b in samples:
            if spec.short_id == "hamming" and len(a) != len(b):
                continue
            value = fn(a, b)
            assert 0.0 <= value <= 1.0, spec.id
            if spec.symmetric:
                assert value == pytest.approx(fn(b, a)), spec.id


def test_planned_algorithms_not_registered() -> None:
    ids = algorithms.REGISTRY.ids()
    for planned in (
        "needleman_wunsch",
        "smith_waterman",
        "simhash",
        "minhash",
        "dbscan",
        "daitch_mokotoff",
    ):
        assert not any(planned in i for i in ids)
