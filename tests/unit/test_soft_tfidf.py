"""Soft TF-IDF (0.4, P1): one-to-one alignment, range, symmetry and a hand-computed example."""

from __future__ import annotations

import math
import random

import pytest

from idem import algorithms
from idem.errors import ConfigurationError
from idem.similarity import TfidfModel
from idem.similarity.soft_tfidf import SoftTfidf

CORPUS = ["john smith", "jon smith", "mary jones", "acme widgets", "globex corp", "initech"]


@pytest.fixture(scope="module")
def model() -> TfidfModel:
    return TfidfModel.fit(CORPUS)


def test_identical_strings_score_one_and_disjoint_zero(model: TfidfModel) -> None:
    soft = SoftTfidf(model, threshold=0.9)
    assert soft("john smith", "john smith") == pytest.approx(1.0)
    assert soft("acme", "zzzz") == 0.0
    assert soft("", "john") == 0.0
    assert soft("!!!", "john") == 0.0


def test_hand_computed_directional_score(model: TfidfModel) -> None:
    # Tokens: "jon" and "john" are close under Jaro–Winkler (>= 0.9); "smith" matches exactly.
    soft = SoftTfidf(model, threshold=0.9)
    score, alignments = soft.directional("jon smith", "john smith")
    vs = model.vector("jon smith")
    vt = model.vector("john smith")
    jw = algorithms.create("jaro_winkler")
    sim_jon_john = jw("jon", "john")
    expected = vs["jon"] * vt["john"] * sim_jon_john + vs["smith"] * vt["smith"] * 1.0
    assert score == pytest.approx(expected, rel=1e-12)
    assert {(a.source, a.target) for a in alignments} == {("jon", "john"), ("smith", "smith")}


def test_symmetric_and_in_range_on_random_pairs(model: TfidfModel) -> None:
    soft = SoftTfidf(model, threshold=0.8)
    rng = random.Random(3)  # test data only
    words = [
        "john",
        "jon",
        "smith",
        "smyth",
        "mary",
        "marie",
        "acme",
        "acne",
        "widgets",
        "wigets",
        "x",
    ]
    for _ in range(300):
        a = " ".join(rng.choice(words) for _ in range(rng.randint(1, 4)))
        b = " ".join(rng.choice(words) for _ in range(rng.randint(1, 4)))
        value = soft(a, b)
        assert 0.0 <= value <= 1.0
        assert value == pytest.approx(soft(b, a), abs=1e-12)


def test_one_to_one_alignment_prevents_many_to_one_inflation() -> None:
    # Two near-identical tokens on the left must not both claim the single token on the right.
    corpus = TfidfModel.fit(["alpha beta", "alphas beta", "gamma"])
    soft = SoftTfidf(corpus, threshold=0.8)
    score, alignments = soft.directional("alpha alphas", "alpha")
    targets = [a.target for a in alignments]
    assert targets.count("alpha") <= 1
    assert score <= 1.0
    # Many-to-one matching would add both contributions to the single "alpha" (inflation > 1).
    many_to_one = sum(
        corpus.vector("alpha alphas")[w] * corpus.vector("alpha")["alpha"]
        for w in ("alpha", "alphas")
    )
    assert many_to_one > 1.0


def test_threshold_and_inner_similarity_are_configurable(model: TfidfModel) -> None:
    strict = SoftTfidf(model, threshold=0.99)
    loose = SoftTfidf(model, threshold=0.5)
    assert strict("jon smith", "john smith") <= loose("jon smith", "john smith")
    levenshtein_based = SoftTfidf(model, inner="similarity.levenshtein", threshold=0.7)
    assert 0.0 <= levenshtein_based("jon smith", "john smith") <= 1.0
    with pytest.raises(ConfigurationError):
        SoftTfidf(model, threshold=0.0)
    with pytest.raises(ConfigurationError):
        SoftTfidf(model, inner="distance.levenshtein")
    with pytest.raises(ConfigurationError):
        SoftTfidf(model, inner="similarity.nope")


def test_fingerprint_depends_on_model_inner_and_threshold(model: TfidfModel) -> None:
    base = SoftTfidf(model, threshold=0.9)
    assert base.fingerprint == SoftTfidf(model, threshold=0.9).fingerprint
    assert base.fingerprint != SoftTfidf(model, threshold=0.8).fingerprint
    other_model = TfidfModel.fit(["completely different corpus"])
    assert base.fingerprint != SoftTfidf(other_model, threshold=0.9).fingerprint
    assert base.as_comparison_function().function_version == base.fingerprint


def test_alignments_explain_both_directions(model: TfidfModel) -> None:
    soft = SoftTfidf(model, threshold=0.9)
    explanation = soft.alignments("jon smith", "john smith")
    assert set(explanation) == {"left_to_right", "right_to_left"}
    assert explanation["left_to_right"] and explanation["right_to_left"]
    for a in explanation["left_to_right"]:
        assert math.isfinite(a.contribution) and a.contribution >= 0.0
        assert 0.0 < a.inner <= 1.0


def test_registry_lists_soft_tfidf_metadata_only() -> None:
    spec = algorithms.describe("soft_tfidf")
    assert spec.fitted and spec.function is None
    with pytest.raises(ConfigurationError):
        algorithms.create("soft_tfidf")


def test_random_adversarial_inputs_stay_in_range(model: TfidfModel) -> None:
    soft = SoftTfidf(model, threshold=0.5)
    letters = "abcdefghijklmnopqrstuvwxyz"
    rng = random.Random(9)
    for _ in range(200):
        a = " ".join(
            "".join(rng.choice(letters) for _ in range(rng.randint(1, 6)))
            for _ in range(rng.randint(1, 8))
        )
        b = " ".join(
            "".join(rng.choice(letters) for _ in range(rng.randint(1, 6)))
            for _ in range(rng.randint(1, 8))
        )
        assert 0.0 <= soft(a, b) <= 1.0
    assert math.isfinite(soft("a" * 500, "a" * 500))
