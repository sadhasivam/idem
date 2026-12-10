"""Matcher configuration review against labelled pairs and reviewed-fingerprint binding."""

from __future__ import annotations

import pytest

from idem.blocking import CandidateGenerator, ExactBlock
from idem.contracts import RecordKey, make_records
from idem.errors import ConfigurationError
from idem.matching import (
    Decision,
    DecisionPolicy,
    FieldComparison,
    Matcher,
    review_matcher,
)

K = RecordKey
F = ["name", "zip", "phone"]
LEFT = make_records(
    [
        {"id": "1", "name": "Acme Corp", "zip": "19103", "phone": None},
        {"id": "2", "name": "Globex", "zip": "19103", "phone": "555"},
        {"id": "3", "name": "Initech", "zip": "19103", "phone": None},
    ],
    source="L",
    id_field="id",
    fields=F,
)
RIGHT = make_records(
    [
        {"id": "a", "name": "ACME Corporation", "zip": "19103", "phone": "111"},
        {"id": "b", "name": "Globex Inc", "zip": "19103", "phone": "555"},
        {"id": "c", "name": "Umbrella", "zip": "19103", "phone": None},
    ],
    source="R",
    id_field="id",
    fields=F,
)
TRUTH = [(K("L", "1"), K("R", "a")), (K("L", "2"), K("R", "b"))]
RECORDS = {r.key: r for r in [*LEFT, *RIGHT]}


def matcher(**kw: object) -> Matcher:
    comps = [
        FieldComparison("name", "jaro_winkler", 0.6),
        FieldComparison("zip", "exact", 0.2),
        FieldComparison("phone", "exact", 0.2),
    ]
    return Matcher(comps, **kw)  # type: ignore[arg-type]


def test_fingerprint_identifies_configuration() -> None:
    a, b = matcher(), matcher()
    assert a.fingerprint == b.fingerprint and a.fingerprint.startswith("wsim1-")
    assert matcher(missing_policy="penalize").fingerprint != a.fingerprint
    assert matcher(min_weight_fraction=0.4).fingerprint != a.fingerprint
    changed = Matcher(
        [FieldComparison("name", "jaro_winkler", 0.5), FieldComparison("zip", "exact", 0.2)]
    )
    assert changed.fingerprint != a.fingerprint
    params = Matcher([FieldComparison("name", "jaro_winkler", 1.0, {"prefix_weight": 0.2})])
    assert params.fingerprint != Matcher([FieldComparison("name", "jaro_winkler", 1.0)]).fingerprint
    s = a.compare_pair(LEFT[0], RIGHT[0])
    assert s.config_fingerprint == a.fingerprint


def test_review_covers_policies_fields_and_warnings() -> None:
    cs = CandidateGenerator([ExactBlock("zip")]).generate(LEFT, RIGHT)
    review = review_matcher(matcher(), cs, RECORDS, TRUTH)
    assert review.fingerprint == matcher().fingerprint
    assert (review.labelled_pairs, review.candidate_pairs, review.missed_by_blocking) == (2, 9, 0)
    assert [p.missing_policy for p in review.policies] == ["renormalize", "penalize", "abstain"]
    abstain = next(p for p in review.policies if p.missing_policy == "abstain")
    assert abstain.insufficient == 7  # only (2,a) and (2,b) have a phone on both sides
    assert review.configured.missing_policy == "renormalize"
    phone = next(f for f in review.fields if f.field == "phone")
    assert phone.missing_in_matches == 0.5
    assert phone.best_f1_without is not None
    zip_ = next(f for f in review.fields if f.field == "zip")
    assert zip_.separation == 0.0  # same zip everywhere: no evidence
    text = " | ".join(review.warnings)
    assert "only 2 labelled true pairs" in text
    assert "'phone' is missing in 50% of labelled matches" in text
    assert "'zip' barely separates" in text
    assert "held-out, entity-disjoint" in review.warnings[-1]
    assert "Acme" not in repr(review) and "Globex" not in repr(review)


def test_review_reports_matches_lost_to_blocking() -> None:
    cs = CandidateGenerator([ExactBlock("phone")]).generate(LEFT, RIGHT)
    review = review_matcher(matcher(), cs, RECORDS, TRUTH)
    assert review.missed_by_blocking == 1
    assert any("never proposed by blocking" in w for w in review.warnings)
    with pytest.raises(ConfigurationError):
        review_matcher(matcher(), cs, RECORDS, [])


def test_decision_policy_bound_to_reviewed_fingerprint() -> None:
    reviewed = matcher()
    policy = DecisionPolicy(0.9, 0.7, reviewed_fingerprint=reviewed.fingerprint)
    assert policy.reviewed and not DecisionPolicy(0.9).reviewed
    pair = reviewed.compare_pair(LEFT[1], RIGHT[1])
    assert policy.decide_pair(pair) is Decision.ACCEPT
    drifted = matcher(missing_policy="penalize").compare_pair(LEFT[1], RIGHT[1])
    with pytest.raises(ConfigurationError, match="differs from the reviewed"):
        policy.decide_pair(drifted)
    # Unbound policies keep plain behaviour.
    assert DecisionPolicy(0.9).decide_pair(drifted) is DecisionPolicy(0.9).decide(drifted.score)


def test_matcher_configuration_is_immutable() -> None:
    m = matcher()
    original = m.fingerprint
    for name, value in (
        ("missing_policy", "penalize"),
        ("min_weight_fraction", 0.1),
        ("comparisons", ()),
        ("fingerprint", "wsim1-forged"),
        ("total_weight", 9.0),
        ("_missing_policy", "penalize"),
        ("anything_new", 1),
    ):
        with pytest.raises(AttributeError):
            setattr(m, name, value)
    with pytest.raises(AttributeError):
        del m.missing_policy
    assert m.fingerprint == original and m.missing_policy == "renormalize"
    with pytest.raises(TypeError):
        m.comparisons[0].params["x"] = 1  # type: ignore[index]
    with pytest.raises(AttributeError):
        m.comparisons[0].weight = 0.9  # type: ignore[misc]
    # Variants are new instances with their own fingerprint.
    variant = m.with_missing_policy("penalize")
    assert variant is not m and variant.fingerprint != original
    assert m.without_field("phone").fingerprint != original
    assert "Acme" not in repr(m) and original in repr(m)


def test_configured_algorithm_is_immutable() -> None:
    from idem import algorithms

    jw = algorithms.create("jaro_winkler", prefix_weight=0.1)
    with pytest.raises(AttributeError):
        jw.params = {"prefix_weight": 0.25}  # type: ignore[misc]
    with pytest.raises(AttributeError):
        jw.spec = algorithms.describe("exact")  # type: ignore[misc]
    with pytest.raises(TypeError):
        jw.params["prefix_weight"] = 0.25  # type: ignore[index]
    assert jw("MARTHA", "MARHTA") == algorithms.create("jaro_winkler")("MARTHA", "MARHTA")


def test_iter_scores_streams_and_filters() -> None:
    import types

    cs = CandidateGenerator([ExactBlock("zip")]).generate(LEFT, RIGHT)
    m = matcher()
    stream = m.iter_scores(cs, RECORDS)
    assert isinstance(stream, types.GeneratorType)
    assert sorted(m.iter_scores(cs, RECORDS), key=lambda s: s.sort_key()) == m.score(cs, RECORDS)
    assert [(s.left, s.right) for s in m.iter_scores(cs, RECORDS)] == [
        (p.left, p.right) for p in cs
    ]  # candidate order
    kept = list(m.iter_scores(cs, RECORDS, min_score=0.8))
    assert kept and all(s.score is not None and s.score >= 0.8 for s in kept)

    class Counting(dict):  # type: ignore[type-arg]
        reads = 0

        def __getitem__(self, key: object) -> object:
            Counting.reads += 1
            return super().__getitem__(key)

    counting = Counting(RECORDS)
    next(m.iter_scores(cs, counting))  # type: ignore[arg-type]
    assert Counting.reads == 2  # one pair scored, not the whole candidate set
    with pytest.raises(ConfigurationError):
        list(m.iter_scores(cs, RECORDS, min_score=1.5))
