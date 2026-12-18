"""Known-answer phonetic vectors (0.4): NYSIIS (original rules) and Double Metaphone.

The vectors below are published or widely quoted examples and hand-checked rule cases. They are
not a claim of linguistic accuracy: phonetic codes are heuristics for blocking and comparison.
A broader differential check against an independent implementation is optional and lives in
tests/differential (skipped unless the reference package is installed).
"""

from __future__ import annotations

import pytest

from idem import algorithms
from idem.phonetics import double_metaphone, nysiis

NYSIIS_VECTORS = {
    "Smith": "SNAT",
    "Schmidt": "SNAD",
    "MacIntosh": "MCANT",
    "Knight": "NAGT",
    "Thompson": "TANPSA",
    "Philip": "FALAP",
    "Wright": "WRAGT",
    "Johnson": "JANSAN",
    "Stevenson": "STAFAN",
    "Kuczewski": "CACSAS",
    "Zhao": "Z",
    "Smyth": "SNYT",  # Y is not a vowel in the original NYSIIS table
    "Ohh": "O",
}

DM_VECTORS = {
    # (word, max_length) -> (primary, alternate); alternate == primary when unambiguous.
    ("Smith", 4): ("SM0", "XMT"),
    ("Schmidt", 4): ("XMT", "SMT"),
    ("Thumb", 4): ("0M", "TM"),
    ("Jose", 4): ("HS", "HS"),
    ("Jose Maria", 4): ("HSMR", "HSMR"),
    ("Michael", 4): ("MKL", "MXL"),
    ("Knight", 4): ("NT", "NT"),
    ("Thompson", 32): ("TMPSN", "TMPSN"),
    ("Wright", 4): ("RT", "RT"),
    ("Philip", 4): ("FLP", "FLP"),
    ("Caesar", 4): ("SSR", "SSR"),
    ("Hugh", 4): ("H", "H"),
    ("Bacchus", 4): ("PKS", "PKS"),
    ("Zhao", 4): ("J", "J"),
    ("Gough", 4): ("KF", "KF"),
    ("Laugh", 4): ("LF", "LF"),
    ("Dumb", 4): ("TM", "TM"),
    ("Campbell", 4): ("KMPL", "KMPL"),
    ("Island", 4): ("ALNT", "ALNT"),
    ("School", 4): ("SKL", "SKL"),
    ("Schneider", 4): ("XNTR", "SNTR"),
}


@pytest.mark.parametrize(("word", "code"), sorted(NYSIIS_VECTORS.items()))
def test_nysiis_known_answers(word: str, code: str) -> None:
    assert nysiis(word) == code


def test_nysiis_ascii_only_and_empty() -> None:
    assert nysiis("") == ""
    assert nysiis("123 --") == ""
    assert nysiis("O'Brien") == nysiis("OBrien")  # punctuation removed, not transliterated
    assert nysiis("Müller") == nysiis("MULLER".replace("U", "U"))[:0] or nysiis("Müller") == nysiis(
        "Mller"
    )


@pytest.mark.parametrize(("word", "max_length"), sorted(DM_VECTORS))
def test_double_metaphone_known_answers(word: str, max_length: int) -> None:
    assert double_metaphone(word, max_length=max_length) == DM_VECTORS[(word, max_length)]


def test_double_metaphone_properties() -> None:
    assert double_metaphone("") == ("", "")
    assert double_metaphone("  -- ") == ("", "")
    for word in ("Smith", "Schmidt", "Thumb", "Robert", "Rupert"):
        primary, alternate = double_metaphone(word)
        assert len(primary) <= 4 and len(alternate) <= 4
        assert double_metaphone(word) == double_metaphone(word)  # deterministic
    assert double_metaphone("Robert") == double_metaphone("robert")  # case-insensitive
    assert double_metaphone("Robert")[0] == double_metaphone("Rupert")[0]
    with pytest.raises(ValueError, match="max_length"):
        double_metaphone("Smith", max_length=0)
    with pytest.raises(TypeError):
        double_metaphone(None)  # type: ignore[arg-type]


def test_double_metaphone_registry_metadata_is_honest() -> None:
    spec = algorithms.describe("double_metaphone")
    assert spec.languages == ("en",)
    assert spec.output_type.startswith("tuple[str, str]")
    assert algorithms.create("double_metaphone", max_length=6)("Schmidt") == double_metaphone(
        "Schmidt", max_length=6
    )
    assert algorithms.describe("nysiis").languages == ("en",)
    assert algorithms.create("nysiis")("Smith") == "SNAT"
