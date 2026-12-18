"""Fellegi–Sunter model (0.4): hand-computed weights, validation, frequency, artifacts."""

from __future__ import annotations

import json
import math

import pytest

from idem.comparison import MISSING_LEVEL, AtLeast, Comparator, ComparisonSpec, Exact, Level
from idem.contracts.linkage import CandidatePair, Record, RecordKey
from idem.errors import ConfigurationError, InputValueError
from idem.matching import MatchingEngine
from idem.probabilistic import (
    SCORE_TYPE,
    FellegiSunterEngine,
    FellegiSunterModel,
    TermFrequency,
    check_population,
    population_fingerprint,
    posterior_from_log2_odds,
)


def name_comparator() -> Comparator:
    return Comparator(
        [
            ComparisonSpec(
                "name",
                (Level("exact", Exact()), Level("near", AtLeast(0.9)), Level("other", None)),
                "similarity.jaro_winkler",
            ),
            ComparisonSpec(
                "city",
                (Level("exact", Exact()), Level("other", None)),
                "similarity.exact",
            ),
        ]
    )


M = {"name": {"exact": 0.9, "near": 0.07, "other": 0.03}, "city": {"exact": 0.95, "other": 0.05}}
U = {"name": {"exact": 0.01, "near": 0.04, "other": 0.95}, "city": {"exact": 0.02, "other": 0.98}}


def model(**overrides: object) -> FellegiSunterModel:
    kwargs: dict[str, object] = {
        "m": M,
        "u": U,
        "prior": 0.01,
        "prior_scope": "all_pairs",
    }
    kwargs.update(overrides)
    return FellegiSunterModel(name_comparator(), **kwargs)  # type: ignore[arg-type]


def rec(source: str, rid: str, **fields: str | None) -> Record:
    return Record(RecordKey(source, rid), fields)


def vec(model_: FellegiSunterModel, left: Record, right: Record):  # type: ignore[no-untyped-def]
    return model_.comparator.compare_pair(left, right)


L_ACME = rec("a", "1", name="Acme Widgets", city="Philadelphia")


def test_weights_and_posterior_match_hand_computation() -> None:
    fs = model()
    right = rec("b", "2", name="ACME WIDGETS", city="Philadelphia")  # exact name, exact city
    score = fs.score(vec(fs, L_ACME, right))
    expected_weight = math.log2(0.9 / 0.01) + math.log2(0.95 / 0.02)
    prior_odds = math.log2(0.01 / 0.99)
    expected_p = 1 / (1 + 2 ** -(prior_odds + expected_weight))
    assert score.status == "SCORED"
    assert score.score_type == SCORE_TYPE
    assert score.match_weight == pytest.approx(expected_weight, rel=1e-12)
    assert score.score == pytest.approx(expected_p, rel=1e-12)
    assert [c.total_bits for c in score.contributions] == pytest.approx(
        [math.log2(0.9 / 0.01), math.log2(0.95 / 0.02)], rel=1e-12
    )


def test_prior_only_when_levels_are_uninformative() -> None:
    flat = model(
        m={
            "name": {"exact": 0.5, "near": 0.25, "other": 0.25},
            "city": {"exact": 0.5, "other": 0.5},
        },
        u={
            "name": {"exact": 0.5, "near": 0.25, "other": 0.25},
            "city": {"exact": 0.5, "other": 0.5},
        },
        prior=0.2,
    )
    score = flat.score(vec(flat, L_ACME, rec("b", "2", name="Zed", city="Oslo")))
    assert score.match_weight == pytest.approx(0.0, abs=1e-12)
    assert score.score == pytest.approx(0.2, rel=1e-12)


def test_missing_is_neutral_by_default_and_modeled_when_asked() -> None:
    neutral = model()
    s = neutral.score(vec(neutral, L_ACME, rec("b", "2", name="Acme Widgets", city=None)))
    assert s.status == "SCORED"  # one field compared is enough
    assert s.contributions[1].level == MISSING_LEVEL and s.contributions[1].total_bits == 0.0

    def with_missing(table: dict[str, float], p: float) -> dict[str, float]:
        return {**{k: v * (1 - p) for k, v in table.items()}, MISSING_LEVEL: p}

    modeled = FellegiSunterModel(
        name_comparator(),
        m={"name": with_missing(M["name"], 0.1), "city": with_missing(M["city"], 0.2)},
        u={"name": with_missing(U["name"], 0.3), "city": with_missing(U["city"], 0.4)},
        prior=0.01,
        prior_scope="all_pairs",
        missing="modeled",
    )
    scored = modeled.score(vec(modeled, L_ACME, rec("b", "2", name="Acme Widgets", city=None)))
    assert scored.contributions[1].total_bits == pytest.approx(math.log2(0.2 / 0.4))


def test_insufficient_evidence_when_too_few_fields_compare() -> None:
    fs = model(min_compared_fields=2)
    score = fs.score(vec(fs, L_ACME, rec("b", "2", name="Acme Widgets", city=None)))
    assert score.status == "INSUFFICIENT_EVIDENCE"
    assert score.score is None and score.match_weight is None


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"prior": 0.0},
        {"prior": 1.0},
        {"prior": float("nan")},
        {"prior_scope": "everything"},
        {"missing": "maybe"},
        {"min_compared_fields": 0},
        {"min_compared_fields": 3},
        {"m": {"name": M["name"]}, "u": U},  # missing comparison
        {"m": {**M, "name": {"exact": 0.9, "near": 0.07, "other": 0.02}}},  # sums to 0.99
        {"m": {**M, "name": {"exact": 1.0, "near": 0.0, "other": 0.0}}},  # 0 and 1 not allowed
        {"m": {**M, "name": {"exact": 0.9, "near": 0.1}}},  # level set mismatch
        {"m": {**M, "name": {"exact": 0.9, "near": 0.07, "other": 0.03, "missing": 0.0}}},
        {"u": {**U, "extra": {"exact": 0.5, "other": 0.5}}},  # unknown comparison
    ],
)
def test_invalid_configurations_are_rejected(bad_kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        model(**bad_kwargs)


def test_contributions_are_reported_per_field() -> None:
    fs = model()
    score = fs.score(vec(fs, L_ACME, rec("b", "2", name="Acme Widgets Inc", city="Philadelphia")))
    names = [c.level for c in score.contributions]
    assert names[0] in {"near", "other"} and names[1] == "exact"
    assert score.match_weight == pytest.approx(sum(c.total_bits for c in score.contributions))


def test_posterior_is_numerically_stable_at_extremes() -> None:
    assert posterior_from_log2_odds(-5000.0) == 0.0
    assert posterior_from_log2_odds(5000.0) == 1.0
    assert posterior_from_log2_odds(0.0) == 0.5
    extreme = model(
        m={
            "name": {"exact": 0.999999, "near": 5e-7, "other": 5e-7},
            "city": {"exact": 0.999999, "other": 1e-6},
        },
        u={
            "name": {"exact": 1e-9, "near": 0.5, "other": 0.5 - 1e-9},
            "city": {"exact": 1e-9, "other": 1 - 1e-9},
        },
        prior=1e-9,
    )
    s = extreme.score(vec(extreme, L_ACME, rec("b", "2", name="Acme Widgets", city="Philadelphia")))
    assert 0.0 <= s.score <= 1.0  # type: ignore[operator]


def test_fingerprint_is_stable_known_answer_and_sensitive() -> None:
    fs = model()
    assert fs.fingerprint == model().fingerprint
    assert fs.fingerprint.startswith("fs1-") and len(fs.fingerprint) == 4 + 16
    assert model(prior=0.02).fingerprint != fs.fingerprint
    assert model(prior_scope="candidate_population").fingerprint != fs.fingerprint


KNOWN_FINGERPRINT = "fs1-881ab85370d88a2f"


def test_known_answer_fingerprint_locks_serialization() -> None:
    """If this changes, every stored model artifact and decision binding changes too."""
    assert model().fingerprint == KNOWN_FINGERPRINT


def test_json_round_trip_preserves_scores_exactly() -> None:
    fs = model()
    text = fs.to_json()
    again = FellegiSunterModel.from_json(text)
    assert again.fingerprint == fs.fingerprint
    right = rec("b", "2", name="ACME WIDGETS", city="Philadelphia")
    a = fs.score(vec(fs, L_ACME, right))
    b = again.score(vec(again, L_ACME, right))
    assert (a.score, a.match_weight, a.contributions) == (b.score, b.match_weight, b.contributions)
    assert json.loads(text)["schema"] == "idem.fellegi-sunter/1"


def test_tampered_artifact_is_refused() -> None:
    data = json.loads(model().to_json())
    data["prior"] = 0.5
    with pytest.raises(ConfigurationError, match="fingerprint"):
        FellegiSunterModel.from_dict(data)
    wrong = json.loads(model().to_json())
    wrong["comparator"][0]["levels"][0]["id"] = "renamed"
    with pytest.raises(ConfigurationError, match="comparator fingerprint"):
        FellegiSunterModel.from_dict(wrong)
    with pytest.raises(ConfigurationError, match="not valid JSON"):
        FellegiSunterModel.from_json("{not json")
    with pytest.raises(ConfigurationError, match="larger"):
        FellegiSunterModel.from_json(" " * 2_000_001)


def test_custom_predicates_must_be_supplied_on_load() -> None:
    from idem.comparison import Custom

    spec = ComparisonSpec(
        "name",
        (
            Level("same_initial", Custom("same_initial", lambda a, b, v: a[:1] == b[:1])),
            Level("o", None),
        ),
        "similarity.jaro_winkler",
    )
    fs = FellegiSunterModel(
        Comparator([spec]),
        m={"name": {"same_initial": 0.8, "o": 0.2}},
        u={"name": {"same_initial": 0.1, "o": 0.9}},
        prior=0.05,
        prior_scope="all_pairs",
    )
    with pytest.raises(ConfigurationError, match="must be supplied"):
        FellegiSunterModel.from_json(fs.to_json())
    rebuilt = FellegiSunterModel.from_json(
        fs.to_json(), predicates={"same_initial": lambda a, b, v: a[:1] == b[:1]}
    )
    assert rebuilt.fingerprint == fs.fingerprint


def test_frequency_tables_are_not_exported_by_default() -> None:
    cities = ["Philadelphia"] * 50 + ["Ada"] * 2 + ["Oslo"] * 3  # stored casefolded
    tf = TermFrequency.from_values(cities, preprocess="casefold", level="exact")
    fs = model().with_frequency({"city": tf})
    safe = fs.to_json()
    assert "philadelphia" not in safe and "ada" not in safe
    assert "counts" not in json.loads(safe)["frequency"]["city"]
    with_values = fs.to_json(include_frequency_values=True)
    assert "philadelphia" in with_values
    rebuilt = FellegiSunterModel.from_json(safe, frequency={"city": tf})
    assert rebuilt.fingerprint == fs.fingerprint
    with pytest.raises(ConfigurationError, match="supplied by the caller"):
        FellegiSunterModel.from_json(safe)
    other = TermFrequency.from_values(["Oslo"] * 4)
    with pytest.raises(ConfigurationError, match="does not match"):
        FellegiSunterModel.from_json(safe, frequency={"city": other})


def test_repr_and_comparison_never_show_values() -> None:
    fs = model()
    secret = rec("a", "9", name="Zyxwvut Synthetic", city="Qwerty")
    text = repr(fs) + repr(vec(fs, secret, rec("b", "8", name="Zyxwvut Synthetic", city="Qwerty")))
    assert "Zyxwvut" not in text and "Qwerty" not in text


def test_term_frequency_rare_common_unseen_and_disabled_equivalence() -> None:
    values = ["smith"] * 2 + ["jones"] + ["garcia"]
    tf = TermFrequency.from_values(values, smoothing=1.0)
    # N=4, K=3, s=1: D=7, f_smith=3/7, f_jones=f_garcia=2/7, F=17/49.
    assert tf.collision == pytest.approx(17 / 49)
    bits_smith, status = tf.adjustment_bits("smith")
    bits_jones, _ = tf.adjustment_bits("jones")
    assert status == "observed"
    assert bits_smith == pytest.approx(math.log2(17 / 9), rel=1e-12)
    assert bits_jones == pytest.approx(math.log2(17 / 4), rel=1e-12)
    assert bits_jones > bits_smith  # rare agreement carries more evidence
    assert tf.adjustment_bits("unknown") == (0.0, "unseen_neutral")
    floor = TermFrequency.from_values(values, unseen="floor")
    bits_unseen, status = floor.adjustment_bits("unknown")
    assert status == "unseen_floor" and bits_unseen > bits_jones


def test_frequency_adjustment_is_separate_and_disabled_equivalently() -> None:
    fs = model()
    right = rec("b", "2", name="Acme Widgets", city="Philadelphia")
    baseline = fs.score(vec(fs, L_ACME, right))
    tf = TermFrequency.from_values(["Philadelphia"] * 90 + ["Oslo"] * 10, preprocess="casefold")
    adjusted_model = fs.with_frequency({"city": tf})
    adjusted = adjusted_model.score(vec(adjusted_model, L_ACME, right), (L_ACME, right))
    city = adjusted.contributions[1]
    assert city.level == "exact"
    assert city.baseline_bits == pytest.approx(math.log2(0.95 / 0.02))
    # Common value: small but non-negative adjustment (F >= f_v^2); rare values get more.
    assert city.tf_bits is not None and 0 <= city.tf_bits < 0.1
    # Rare value agreement (Oslo on both sides) carries more frequency evidence.
    left_oslo = rec("a", "5", name="Acme Widgets", city="Oslo")
    right_oslo = rec("b", "9", name="Acme Widgets", city="Oslo")
    rare = adjusted_model.score(vec(adjusted_model, left_oslo, right_oslo), (left_oslo, right_oslo))
    assert rare.contributions[1].tf_bits is not None
    assert rare.contributions[1].tf_bits > city.tf_bits
    assert city.total_bits == pytest.approx(city.baseline_bits + city.tf_bits)
    assert baseline.contributions[1].tf_bits is None
    # Unseen value agreement with the neutral policy: identical to the baseline.
    left_ada = rec("a", "6", name="Acme Widgets", city="Ada")
    right_ada = rec("b", "3", name="Acme Widgets", city="Ada")
    unseen = adjusted_model.score(vec(adjusted_model, left_ada, right_ada), (left_ada, right_ada))
    plain = fs.score(vec(fs, left_ada, right_ada))
    assert unseen.match_weight == pytest.approx(plain.match_weight)
    assert unseen.contributions[1].tf_status == "unseen_neutral"


def test_frequency_needs_records_and_exact_levels() -> None:
    fs = model().with_frequency({"city": TermFrequency.from_values(["Philadelphia"])})
    right = rec("b", "2", name="Acme Widgets", city="Philadelphia")
    with pytest.raises(ConfigurationError, match="record pair"):
        fs.score(vec(fs, L_ACME, right))
    with pytest.raises(ConfigurationError, match="exact level"):
        model().with_frequency({"name": TermFrequency.from_values(["x"], level="near")})


def test_frequency_validation() -> None:
    with pytest.raises(ConfigurationError):
        TermFrequency.from_values(["", None, "   "])
    with pytest.raises(ConfigurationError):
        TermFrequency.from_values(["a"], smoothing=0.0)
    with pytest.raises(ConfigurationError):
        TermFrequency(
            level="exact",
            preprocess="casefold",
            smoothing=1.0,
            unseen="neutral",
            total=3,
            counts={"a": 2},
        )


def test_engine_is_a_matching_engine_and_sorts_scores() -> None:
    fs = model()
    engine: MatchingEngine = FellegiSunterEngine(fs)
    records = {
        L_ACME.key: L_ACME,
        RecordKey("b", "2"): rec("b", "2", name="Acme Widgets", city="Philadelphia"),
        RecordKey("b", "3"): rec("b", "3", name="Zed", city="Oslo"),
    }
    pairs = [
        CandidatePair(L_ACME.key, RecordKey("b", "3"), ("r1",)),
        CandidatePair(L_ACME.key, RecordKey("b", "2"), ("r2",)),
    ]
    scores = engine.score(pairs, records)
    assert [s.right.record_id for s in scores] == ["2", "3"]
    assert scores[0].rules == ("r2",)
    assert engine.fingerprint == fs.fingerprint
    with pytest.raises(InputValueError, match="unknown record"):
        engine.score([CandidatePair(L_ACME.key, RecordKey("b", "9"))], records)


def test_population_checks() -> None:
    pairs = [(RecordKey("a", "1"), RecordKey("b", "2")), (RecordKey("a", "3"), RecordKey("b", "4"))]
    fp = population_fingerprint(pairs)
    assert fp == population_fingerprint(list(reversed(pairs)))
    assert fp != population_fingerprint(pairs[:1])
    fitted = model(training={"population": fp}, prior_scope="candidate_population")
    assert check_population(fitted, fp) == ()
    warnings = check_population(fitted, population_fingerprint(pairs[:1]))
    assert warnings and "candidate-conditioned" in warnings[0]
