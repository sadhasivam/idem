"""Evaluation against labelled pairs: confusion counts, precision/recall/F1, threshold curves.

Only meaningful with ground truth; IDEM never reports accuracy without labels.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from idem.contracts.linkage import RecordKey

Pair = tuple[RecordKey, RecordKey]


def canonical(pair: Pair, *, dedupe: bool) -> Pair:
    a, b = pair
    return (min(a, b), max(a, b)) if dedupe else (a, b)


@dataclass(frozen=True, slots=True)
class Confusion:
    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int | None

    @property
    def precision(self) -> float | None:
        d = self.true_positive + self.false_positive
        return self.true_positive / d if d else None

    @property
    def recall(self) -> float | None:
        d = self.true_positive + self.false_negative
        return self.true_positive / d if d else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None or p + r == 0:
            return None
        return 2 * p * r / (p + r)


def confusion(
    predicted: Iterable[Pair],
    truth: Iterable[Pair],
    *,
    universe: int | None = None,
    dedupe: bool = False,
) -> Confusion:
    """``universe`` = number of pairs considered (e.g. candidates) to report true negatives."""
    p = {canonical(x, dedupe=dedupe) for x in predicted}
    t = {canonical(x, dedupe=dedupe) for x in truth}
    tp, fp, fn = len(p & t), len(p - t), len(t - p)
    tn = universe - tp - fp - fn if universe is not None else None
    return Confusion(tp, fp, fn, tn)


@dataclass(frozen=True, slots=True)
class ThresholdPoint:
    threshold: float
    predicted: int
    precision: float | None
    recall: float | None
    f1: float | None


def threshold_curve(
    scored: Sequence[tuple[Pair, float | None]],
    truth: Iterable[Pair],
    thresholds: Sequence[float],
    *,
    dedupe: bool = False,
) -> list[ThresholdPoint]:
    t = {canonical(x, dedupe=dedupe) for x in truth}
    out = []
    for threshold in thresholds:
        predicted = [pair for pair, score in scored if score is not None and score >= threshold]
        c = confusion(predicted, t, dedupe=dedupe)
        out.append(ThresholdPoint(threshold, len(predicted), c.precision, c.recall, c.f1))
    return out
