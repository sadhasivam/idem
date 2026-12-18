"""Evaluation against labelled pairs: confusion counts, precision/recall/F1, threshold curves.

Only meaningful with ground truth; IDEM never reports accuracy without labels.
"""

from __future__ import annotations

import hashlib
import itertools
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from idem.contracts.linkage import RecordKey
from idem.errors import ConfigurationError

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

    @property
    def specificity(self) -> float | None:
        if self.true_negative is None:
            return None
        d = self.true_negative + self.false_positive
        return self.true_negative / d if d else None

    @property
    def false_positive_rate(self) -> float | None:
        spec = self.specificity
        return None if spec is None else 1.0 - spec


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


# --- Probabilistic evaluation (0.4) ---------------------------------------------------------
# Labels are explicit. A pair not in the positives is a negative only when negatives are listed
# or the closed world is declared; otherwise it is unlabelled and excluded from every metric.


@dataclass(frozen=True, slots=True)
class LabelSet:
    positives: frozenset[frozenset[RecordKey]]
    negatives: frozenset[frozenset[RecordKey]] | None = None
    closed_world: bool = False

    @classmethod
    def of(
        cls,
        positives: Iterable[Pair],
        negatives: Iterable[Pair] | None = None,
        *,
        closed_world: bool = False,
    ) -> LabelSet:
        pos = frozenset(frozenset(p) for p in positives)
        if not pos:
            raise ConfigurationError("at least one labelled positive pair is required")
        if negatives is None and not closed_world:
            raise ConfigurationError("declare labelled negatives, or closed_world=True")
        if negatives is not None and closed_world:
            raise ConfigurationError("closed_world applies only when negatives are not listed")
        neg = None if negatives is None else frozenset(frozenset(p) for p in negatives)
        if neg is not None and (pos & neg):
            raise ConfigurationError("a pair cannot be both a positive and a negative label")
        return cls(pos, neg, closed_world)

    def label(self, pair: Pair) -> bool | None:
        """True (match), False (non-match) or None (unlabelled)."""
        key = frozenset(pair)
        if key in self.positives:
            return True
        if self.closed_world:
            return False
        if self.negatives is not None and key in self.negatives:
            return False
        return None


@dataclass(frozen=True, slots=True)
class MetricPoint:
    """Confusion-based metrics at one threshold over labelled entries. ``None`` = undefined."""

    threshold: float
    predicted: int
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float | None
    recall: float | None
    specificity: float | None
    false_positive_rate: float | None
    f1: float | None


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def _f1(p: float | None, r: float | None) -> float | None:
    if p is None or r is None or p + r == 0:
        return None
    return 2 * p * r / (p + r)


def sweep(
    entries: Sequence[tuple[float | None, bool]], thresholds: Sequence[float]
) -> tuple[MetricPoint, ...]:
    """Metrics at each threshold. ``entries`` are ``(score or None, is_positive)`` for labelled
    pairs. A ``None`` score (abstention) is never predicted positive; it is counted in the
    negative column it belongs to."""
    if not thresholds:
        raise ConfigurationError("at least one threshold is required")
    positives = sum(1 for _, y in entries if y)
    negatives = len(entries) - positives
    out = []
    for t in thresholds:
        tp = fp = 0
        for score, label in entries:
            if score is not None and score >= t:
                if label:
                    tp += 1
                else:
                    fp += 1
        fn, tn = positives - tp, negatives - fp
        precision = _ratio(tp, tp + fp)
        recall = _ratio(tp, positives)
        spec = _ratio(tn, tn + fp)
        out.append(
            MetricPoint(
                float(t),
                tp + fp,
                tp,
                fp,
                fn,
                tn,
                precision,
                recall,
                spec,
                None if spec is None else 1.0 - spec,
                _f1(precision, recall),
            )
        )
    return tuple(out)


def roc_points(entries: Sequence[tuple[float | None, bool]]) -> list[tuple[float, float]]:
    """(FPR, TPR) points from (1, 1) down to (0, 0) in threshold order. Abstentions are never
    predicted positive. Empty if there are no positives or no negatives."""
    positives = sum(1 for _, y in entries if y)
    negatives = len(entries) - positives
    if positives == 0 or negatives == 0:
        return []
    points = [(0.0, 0.0)]
    tp = fp = 0
    for score in sorted({s for s, _ in entries if s is not None}, reverse=True):
        for s, label in entries:
            if s == score:
                if label:
                    tp += 1
                else:
                    fp += 1
        points.append((fp / negatives, tp / positives))
    if points[-1] != (1.0, 1.0):
        points.append((1.0, 1.0))
    return points


def auc_roc(entries: Sequence[tuple[float | None, bool]]) -> float | None:
    """Area under the ROC curve (trapezoid over threshold points). ``None`` if undefined."""
    points = roc_points(entries)
    if not points:
        return None
    points.sort()
    return sum((x2 - x1) * (y1 + y2) / 2.0 for (x1, y1), (x2, y2) in itertools.pairwise(points))


def pr_points(entries: Sequence[tuple[float | None, bool]]) -> list[tuple[float, float | None]]:
    """(recall, precision) at each distinct score (descending). Precision is ``None`` when no
    pair is predicted at that threshold."""
    positives = sum(1 for _, y in entries if y)
    if positives == 0:
        return []
    out: list[tuple[float, float | None]] = []
    tp = fp = 0
    for score in sorted({s for s, _ in entries if s is not None}, reverse=True):
        for s, label in entries:
            if s == score:
                if label:
                    tp += 1
                else:
                    fp += 1
        out.append((tp / positives, _ratio(tp, tp + fp)))
    return out


def average_precision(entries: Sequence[tuple[float | None, bool]]) -> float | None:
    """Step-wise average precision: Σ (R_k − R_{k−1}) · P_k. ``None`` without positives."""
    points = pr_points(entries)
    if not points:
        return None
    total, previous = 0.0, 0.0
    for recall, precision in points:
        if precision is not None:
            total += (recall - previous) * precision
        previous = recall
    return total


def brier_score(entries: Sequence[tuple[float | None, bool]]) -> tuple[float | None, int]:
    """Mean squared error of probabilities against labels, and the number of scored entries.

    Only meaningful for probabilities; abstentions are excluded and counted by the caller.
    """
    scored = [(float(s), 1.0 if y else 0.0) for s, y in entries if s is not None]
    if not scored:
        return None, 0
    return sum((p - y) ** 2 for p, y in scored) / len(scored), len(scored)


@dataclass(frozen=True, slots=True)
class ReliabilityBin:
    lower: float
    upper: float
    count: int
    mean_predicted: float | None
    observed_rate: float | None


@dataclass(frozen=True, slots=True)
class Reliability:
    bins: tuple[ReliabilityBin, ...]
    scored: int
    expected_calibration_error: float | None


def reliability(entries: Sequence[tuple[float | None, bool]], bins: int = 10) -> Reliability:
    """Equal-width reliability bins over [0, 1]. Empty bins report ``None``."""
    if isinstance(bins, bool) or not isinstance(bins, int) or not 1 <= bins <= 100:
        raise ConfigurationError("bins must be an integer between 1 and 100")
    counts = [0] * bins
    pred = [0.0] * bins
    obs = [0.0] * bins
    scored = 0
    for score, label in entries:
        if score is None:
            continue
        if not 0.0 <= score <= 1.0:
            raise ConfigurationError("reliability is defined for probabilities in [0, 1] only")
        index = min(int(score * bins), bins - 1)
        counts[index] += 1
        pred[index] += score
        obs[index] += 1.0 if label else 0.0
        scored += 1
    out = []
    ece = 0.0 if scored else None
    for i in range(bins):
        n = counts[i]
        mean_p = pred[i] / n if n else None
        rate = obs[i] / n if n else None
        if n and ece is not None and mean_p is not None and rate is not None:
            ece += n / scored * abs(rate - mean_p)
        out.append(ReliabilityBin(i / bins, (i + 1) / bins, n, mean_p, rate))
    return Reliability(tuple(out), scored, ece)


@dataclass(frozen=True, slots=True)
class RecallReport:
    """Three recall figures that must never be read as one number."""

    positives: int
    in_candidates: int
    accepted: int
    candidate_recall: float | None
    conditional_scoring_recall: float | None
    end_to_end_recall: float | None


def recall_report(
    positives: Iterable[Pair],
    candidates: Iterable[Pair],
    accepted: Iterable[Pair],
    *,
    dedupe: bool = False,
) -> RecallReport:
    """Candidate recall: labelled positives proposed by blocking. Conditional scoring recall:
    accepted among those. End-to-end recall: accepted among all labelled positives, so pairs
    that blocking never proposed count as misses."""
    pos = {frozenset(canonical(p, dedupe=dedupe)) for p in positives}
    cand = {frozenset(canonical(p, dedupe=dedupe)) for p in candidates}
    acc = {frozenset(canonical(p, dedupe=dedupe)) for p in accepted}
    in_c = pos & cand
    acc_pos = acc & pos
    return RecallReport(
        len(pos),
        len(in_c),
        len(acc_pos),
        _ratio(len(in_c), len(pos)),
        _ratio(len(acc_pos & in_c), len(in_c)),
        _ratio(len(acc_pos), len(pos)),
    )


def split_entity_disjoint(
    keys: Iterable[RecordKey],
    positives: Iterable[Pair],
    fractions: Mapping[str, float],
    *,
    seed: int = 0,
) -> dict[str, frozenset[RecordKey]]:
    """Assign records to splits so that records linked by a positive pair share a split.

    Groups are the connected components of the positive-pair graph (a stand-in for entities,
    which the caller only knows through labels). Each group goes to a split by a seeded SHA-256
    draw, so the result is deterministic and independent of input order.
    """
    if not fractions or any(not isinstance(v, (int, float)) or v <= 0 for v in fractions.values()):
        raise ConfigurationError("split fractions must be positive numbers")
    total = sum(fractions.values())
    if abs(total - 1.0) > 1e-9:
        raise ConfigurationError("split fractions must sum to 1")
    parent: dict[RecordKey, RecordKey] = {}

    def find(x: RecordKey) -> RecordKey:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for pair in positives:
        a, b = tuple(pair)
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups: dict[RecordKey, list[RecordKey]] = defaultdict(list)
    for key in set(keys) | set(parent):
        groups[find(key)].append(key)
    names = sorted(fractions)
    cumulative: list[tuple[float, str]] = []
    running = 0.0
    for name in names:
        running += fractions[name] / total
        cumulative.append((running, name))
    out: dict[str, set[RecordKey]] = {name: set() for name in names}
    for root in sorted(groups):
        digest = hashlib.sha256(f"{seed}|{root}".encode()).digest()
        draw = int.from_bytes(digest[:8], "big") / 2**64
        split = next((name for bound, name in cumulative if draw < bound), names[-1])
        out[split].update(groups[root])
    return {name: frozenset(members) for name, members in out.items()}


def partition_pairs(
    pairs: Iterable[Pair], assignment: Mapping[str, frozenset[RecordKey]]
) -> tuple[dict[str, list[Pair]], int]:
    """Pairs whose two records share a split, grouped by split; and the number dropped."""
    owner: dict[RecordKey, str] = {}
    for name, members in assignment.items():
        for key in members:
            owner[key] = name
    out: dict[str, list[Pair]] = {name: [] for name in assignment}
    dropped = 0
    for pair in pairs:
        a, b = pair
        if a in owner and b in owner and owner[a] == owner[b]:
            out[owner[a]].append(pair)
        else:
            dropped += 1
    return out, dropped
