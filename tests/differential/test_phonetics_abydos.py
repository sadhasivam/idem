"""Optional differential check (development only).

Compares Double Metaphone and NYSIIS with the independent reference package ``abydos`` on a
deterministic generated name list. The reference is GPLv3+ and is not a dependency of IDEM: this
test is skipped unless ``abydos`` is importable. The names are generated here; no reference code or
outputs are stored in the repository. Run it in a separate environment:

    uv pip install --python <venv> abydos==0.5.0
    <venv>/bin/python -m pytest tests/differential -q
"""

from __future__ import annotations

import random

import pytest

from idem.phonetics import double_metaphone, nysiis

abydos_phonetic = pytest.importorskip("abydos.phonetic")


def _names(count: int = 300) -> list[str]:
    rng = random.Random(20261216)  # test data only
    letters = "AEIOUYBCDFGHJKLMNPQRSTVWXZ"
    return [
        "".join(rng.choice(letters) for _ in range(rng.randint(3, 10))).capitalize()
        for _ in range(count)
    ]


def test_nysiis_matches_reference_on_generated_names() -> None:
    reference = abydos_phonetic.NYSIIS()
    mismatches = [w for w in _names() if nysiis(w) != reference.encode(w)]
    assert mismatches == []


def test_double_metaphone_matches_reference_on_generated_names() -> None:
    reference = abydos_phonetic.DoubleMetaphone()
    mismatches = []
    for word in _names():
        expected_primary, expected_alternate = reference.encode(word)
        # The reference leaves the alternate empty when it equals the primary; IDEM repeats it.
        expected = (expected_primary, expected_alternate or expected_primary)
        if double_metaphone(word, max_length=32) != expected:
            mismatches.append(word)
    assert mismatches == []
