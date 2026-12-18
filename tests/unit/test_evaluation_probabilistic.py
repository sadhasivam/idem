"""Probabilistic evaluation (0.4): hand-computed confusion, curves, calibration, recall, splits."""

from __future__ import annotations

import math

import pytest

from idem.contracts.linkage import RecordKey
from idem.errors import ConfigurationError
from idem.evaluation import (
    LabelSet,
    auc_roc,
    average_precision,
    brier_score,
    partition_pairs,
    pr_points,
    recall_report,
    reliability,
    roc_points,
    split_entity_disjoint,
    sweep,
)


def k(source: str, rid: str) -> RecordKey:
    return RecordKey(source, rid)


A = [k("a", str(i)) for i in range(6)]
B = [k("b", str(i)) for i in range(6)]
PAIR = [(A[i], B[i]) for i in range(6)]

# (score, label) for six labelled pairs; one abstention (None) on a positive.
ENTRIES: list[tuple[float | None, bool]] = [
    (0.95, True),
    (0.80, True),
    (0.70, False),
    (0.55, True),
    (0.30, False),
    (None, True),
]


def test_label_set_semantics() -> None:
    labels = LabelSet.of(PAIR[:2], PAIR[2:4])
    assert labels.label(PAIR[0]) is True
    assert labels.label((PAIR[0][1], PAIR[0][0])) is True  # unordered identity
    assert labels.label(PAIR[2]) is False
    assert labels.label(PAIR[5]) is None  # unlabelled, never a negative
    closed = LabelSet.of(PAIR[:2], closed_world=True)
    assert closed.label(PAIR[5]) is False
    with pytest.raises(ConfigurationError):
        LabelSet.of(PAIR[:2])  # negatives must be declared
    with pytest.raises(ConfigurationError):
        LabelSet.of(PAIR[:2], PAIR[1:3])  # overlap
    with pytest.raises(ConfigurationError):
        LabelSet.of([])


def test_sweep_matches_hand_confusion_matrix() -> None:
    (point,) = sweep(ENTRIES, [0.6])
    # predicted (>= 0.6): 0.95 T, 0.80 T, 0.70 F  -> tp 2, fp 1; positives 4 (one abstained),
    # negatives 2 -> fn 2 (0.55 and abstained), tn 1.
    assert (point.tp, point.fp, point.fn, point.tn) == (2, 1, 2, 1)
    assert point.predicted == 3
    assert point.precision == pytest.approx(2 / 3)
    assert point.recall == pytest.approx(2 / 4)
    assert point.specificity == pytest.approx(1 / 2)
    assert point.false_positive_rate == pytest.approx(1 / 2)
    assert point.f1 == pytest.approx(2 * (2 / 3) * 0.5 / (2 / 3 + 0.5))


def test_undefined_metrics_are_none_not_zero() -> None:
    (high,) = sweep(ENTRIES, [0.99])  # nothing predicted: precision undefined
    assert high.precision is None and high.tp == 0
    assert high.recall == 0.0
    only_negatives = [(0.9, False), (0.1, False)]
    (p,) = sweep(only_negatives, [0.5])
    assert p.recall is None  # no positives
    assert p.specificity == pytest.approx(0.5)
    with pytest.raises(ConfigurationError):
        sweep(ENTRIES, [])


def test_roc_auc_and_pr_average_precision() -> None:
    points = roc_points(ENTRIES)
    assert points[0] == (0.0, 0.0) and points[-1] == (1.0, 1.0)
    # Hand-computed (FPR, TPR) in threshold order, P = 4, N = 2; the abstained positive only
    # reaches TPR 1 at the last point:
    # (0,0) (0,.25) (0,.5) (.5,.5) (.5,.75) (1,.75) (1,1)
    assert points == [
        (0.0, 0.0),
        (0.0, 0.25),
        (0.0, 0.5),
        (0.5, 0.5),
        (0.5, 0.75),
        (1.0, 0.75),
        (1.0, 1.0),
    ]
    # Trapezoids: 0.5 * (0.5 + 0.5) / 2 = 0.25 ; 0.5 * (0.75 + 0.75) / 2 = 0.375  -> 0.625
    assert auc_roc(ENTRIES) == pytest.approx(0.625)
    assert auc_roc([(0.9, True), (0.8, False)]) == pytest.approx(1.0)  # perfect ranking
    assert auc_roc([(0.8, True), (0.9, False)]) == pytest.approx(0.0)  # inverted ranking
    assert auc_roc([(0.9, True)]) is None  # no negatives
    recall_precision = pr_points(ENTRIES)
    assert recall_precision[0] == (0.25, 1.0)
    assert recall_precision[1] == (0.5, pytest.approx(1.0))
    # Step-wise AP: 0.25*1 + 0.25*1 + 0*(2/3) + 0.25*(3/4) + 0*(3/5) = 0.6875
    assert average_precision(ENTRIES) == pytest.approx(0.6875)
    assert average_precision([(0.9, False)]) is None


def test_brier_score_and_reliability_bins() -> None:
    probs = [(0.9, True), (0.2, False), (0.6, True), (None, True)]
    score, n = brier_score(probs)
    assert n == 3
    assert score == pytest.approx(((0.9 - 1) ** 2 + (0.2 - 0) ** 2 + (0.6 - 1) ** 2) / 3)
    assert brier_score([(None, True)]) == (None, 0)
    rel = reliability(probs, bins=5)
    assert rel.scored == 3
    nonempty = [b for b in rel.bins if b.count]
    assert {b.count for b in nonempty} == {1}
    assert rel.bins[-1].count == 1  # 0.9 falls in the last bin
    empty = next(b for b in rel.bins if b.count == 0)
    assert empty.mean_predicted is None and empty.observed_rate is None
    expected_ece = sum(
        abs(b.observed_rate - b.mean_predicted) / rel.scored for b in rel.bins if b.count
    )
    assert rel.expected_calibration_error == pytest.approx(expected_ece)
    with pytest.raises(ConfigurationError):
        reliability([(1.5, True)])
    with pytest.raises(ConfigurationError):
        reliability([(0.5, True)], bins=0)


def test_three_recalls_are_distinct() -> None:
    positives = [(A[0], B[0]), (A[1], B[1]), (A[2], B[2]), (A[3], B[3])]
    candidates = [(A[0], B[0]), (A[1], B[1]), (A[4], B[4])]  # blocking missed two positives
    accepted = [(A[0], B[0]), (A[4], B[4])]
    report = recall_report(positives, candidates, accepted)
    assert report.positives == 4 and report.in_candidates == 2 and report.accepted == 1
    assert report.candidate_recall == pytest.approx(0.5)
    assert report.conditional_scoring_recall == pytest.approx(0.5)
    assert report.end_to_end_recall == pytest.approx(0.25)
    assert recall_report([], [], []).candidate_recall is None


def test_entity_disjoint_split_is_deterministic_and_respects_links() -> None:
    keys = [k("a", f"{i}") for i in range(30)] + [k("b", f"{i}") for i in range(30)]
    positives = [(k("a", str(i)), k("b", str(i))) for i in range(30)]
    fractions = {"train": 0.6, "test": 0.4}
    split_a = split_entity_disjoint(keys, positives, fractions, seed=3)
    split_b = split_entity_disjoint(list(reversed(keys)), positives, fractions, seed=3)
    assert split_a == split_b
    assert set().union(*split_a.values()) == set(keys)
    assert not (split_a["train"] & split_a["test"])
    pairs, dropped = partition_pairs(positives, split_a)
    assert dropped == 0
    assert sum(len(v) for v in pairs.values()) == 30
    assert split_entity_disjoint(keys, positives, fractions, seed=4).keys() == split_a.keys()
    with pytest.raises(ConfigurationError):
        split_entity_disjoint(keys, positives, {"a": 0.5, "b": 0.6})
    with pytest.raises(ConfigurationError):
        split_entity_disjoint(keys, positives, {"a": 1.0, "b": 0.0})


def test_pairs_that_cross_splits_are_dropped_and_counted() -> None:
    assignment = {
        "train": frozenset({k("a", "1"), k("b", "1")}),
        "test": frozenset({k("a", "2"), k("b", "2")}),
    }
    pairs = [(k("a", "1"), k("b", "1")), (k("a", "1"), k("b", "2"))]
    grouped, dropped = partition_pairs(pairs, assignment)
    assert grouped["train"] == [pairs[0]] and grouped["test"] == []
    assert dropped == 1


def test_nan_probability_is_refused_by_reliability() -> None:
    with pytest.raises(ConfigurationError):
        reliability([(float("nan"), True)])
    assert not math.isnan(brier_score([(0.5, True)])[0])  # type: ignore[arg-type]
