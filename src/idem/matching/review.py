"""Review a weighted-matcher configuration against labelled pairs (0.3).

Weights, thresholds and missing-value policies are caller policy. Before they drive decisions
they should be reviewed on labelled data; :func:`review_matcher` makes that review explicit and
repeatable:

* every missing policy (renormalize / penalize / abstain) scored on the same candidates, with
  its best-F1 threshold, precision, recall and INSUFFICIENT_EVIDENCE count;
* per field: weight, missing rate among labelled matches and non-matches, mean similarity on
  matches vs non-matches (separation), and the best F1 when the field is removed (ablation);
* warnings for weak evidence (few labels, fields often missing, fields with no separation,
  matches lost to blocking, in-sample evaluation);
* ``fingerprint`` of the reviewed configuration, to bind a
  :class:`~idem.matching.DecisionPolicy` (``reviewed_fingerprint=``).

Evaluation covers candidate pairs only: labelled pairs that blocking never proposed are counted
as ``missed_by_blocking`` and lower every policy's recall (scoring recall ≠ blocking recall).
Labels used here should be held out and entity-disjoint from any data used to choose weights;
the review cannot verify that and always says so.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from idem.contracts.linkage import CandidatePair, Record, RecordKey
from idem.errors import ConfigurationError
from idem.evaluation import ThresholdPoint, canonical, threshold_curve
from idem.matching.weighted import Matcher, MissingPolicy, PairScore

Pair = tuple[RecordKey, RecordKey]
POLICIES: tuple[MissingPolicy, ...] = ("renormalize", "penalize", "abstain")
DEFAULT_THRESHOLDS = tuple(round(x * 0.05, 2) for x in range(6, 21))
MIN_LABELS = 30
MISSING_WARN = 0.2
SEPARATION_WARN = 0.05


@dataclass(frozen=True, slots=True)
class PolicyReview:
    missing_policy: MissingPolicy
    insufficient: int
    best: ThresholdPoint | None
    curve: tuple[ThresholdPoint, ...]


@dataclass(frozen=True, slots=True)
class FieldReview:
    field: str
    weight: float
    missing_in_matches: float | None
    missing_in_non_matches: float | None
    mean_similarity_matches: float | None
    mean_similarity_non_matches: float | None
    best_f1_without: float | None

    @property
    def separation(self) -> float | None:
        a, b = self.mean_similarity_matches, self.mean_similarity_non_matches
        return None if a is None or b is None else a - b


@dataclass(frozen=True, slots=True)
class MatcherReview:
    fingerprint: str
    missing_policy: MissingPolicy
    labelled_pairs: int
    candidate_pairs: int
    labelled_in_candidates: int
    missed_by_blocking: int
    policies: tuple[PolicyReview, ...]
    fields: tuple[FieldReview, ...]
    warnings: tuple[str, ...] = field(default=())

    @property
    def configured(self) -> PolicyReview:
        return next(p for p in self.policies if p.missing_policy == self.missing_policy)

    @property
    def best_f1(self) -> float | None:
        best = self.configured.best
        return None if best is None else best.f1


def _best(curve: Sequence[ThresholdPoint]) -> ThresholdPoint | None:
    scored = [p for p in curve if p.f1 is not None]
    # Highest F1; ties -> higher threshold (the more conservative choice).
    return max(scored, key=lambda p: (p.f1, p.threshold)) if scored else None


def _curve(
    scores: Sequence[PairScore], truth: set[Pair], thresholds: Sequence[float], dedupe: bool
) -> tuple[ThresholdPoint, ...]:
    return tuple(
        threshold_curve(
            [((s.left, s.right), s.score) for s in scores], truth, thresholds, dedupe=dedupe
        )
    )


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def review_matcher(
    matcher: Matcher,
    candidates: Iterable[CandidatePair],
    records: Mapping[RecordKey, Record],
    true_pairs: Iterable[Pair],
    *,
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
    dedupe: bool = False,
) -> MatcherReview:
    """Score ``candidates`` under every missing policy and per-field ablation against labels."""
    cands = list(candidates)
    truth = {canonical(p, dedupe=dedupe) for p in true_pairs}
    if not truth:
        raise ConfigurationError("review_matcher needs at least one labelled true pair")
    if not thresholds:
        raise ConfigurationError("at least one threshold is required")
    cand_keys = {canonical((c.left, c.right), dedupe=dedupe) for c in cands}
    in_cands = len(truth & cand_keys)

    policies = []
    for policy in POLICIES:
        m = matcher if policy == matcher.missing_policy else matcher.with_missing_policy(policy)
        scores = m.score(cands, records)
        curve = _curve(scores, truth, thresholds, dedupe)
        insufficient = sum(1 for s in scores if s.score is None)
        policies.append(PolicyReview(policy, insufficient, _best(curve), curve))

    base_scores = matcher.score(cands, records)
    fields = []
    for comparison in matcher.comparisons:
        miss_m: list[bool] = []
        miss_n: list[bool] = []
        sim_m: list[float] = []
        sim_n: list[float] = []
        for s in base_scores:
            is_match = canonical((s.left, s.right), dedupe=dedupe) in truth
            contrib = next(c for c in s.contributions if c.field == comparison.field)
            (miss_m if is_match else miss_n).append(contrib.missing is not None)
            if contrib.similarity is not None:
                (sim_m if is_match else sim_n).append(contrib.similarity)
        without = None
        if len({c.field for c in matcher.comparisons}) > 1:
            ablated = matcher.without_field(comparison.field).score(cands, records)
            best = _best(_curve(ablated, truth, thresholds, dedupe))
            without = None if best is None else best.f1
        fields.append(
            FieldReview(
                comparison.field,
                float(comparison.weight),
                _mean([float(x) for x in miss_m]),
                _mean([float(x) for x in miss_n]),
                _mean(sim_m),
                _mean(sim_n),
                without,
            )
        )

    review = MatcherReview(
        fingerprint=matcher.fingerprint,
        missing_policy=matcher.missing_policy,
        labelled_pairs=len(truth),
        candidate_pairs=len(cand_keys),
        labelled_in_candidates=in_cands,
        missed_by_blocking=len(truth) - in_cands,
        policies=tuple(policies),
        fields=tuple(fields),
    )
    return _with_warnings(review)


def _with_warnings(r: MatcherReview) -> MatcherReview:
    w = []
    if r.labelled_pairs < MIN_LABELS:
        w.append(
            f"only {r.labelled_pairs} labelled true pairs (< {MIN_LABELS}); weights and "
            "thresholds are weakly supported"
        )
    if r.missed_by_blocking:
        w.append(
            f"{r.missed_by_blocking} labelled pair(s) were never proposed by blocking; no "
            "weight or threshold can recover them"
        )
    best_overall = max(
        (p for p in r.policies if p.best is not None and p.best.f1 is not None),
        key=lambda p: p.best.f1 if p.best and p.best.f1 is not None else -1.0,
        default=None,
    )
    configured_f1 = r.best_f1
    if (
        best_overall is not None
        and best_overall.best is not None
        and best_overall.best.f1 is not None
        and best_overall.missing_policy != r.missing_policy
        and (configured_f1 is None or best_overall.best.f1 > configured_f1 + 1e-9)
    ):
        w.append(
            f"missing policy {best_overall.missing_policy!r} reaches a higher best F1 "
            f"({best_overall.best.f1:.3f}) than the configured {r.missing_policy!r}"
        )
    for f in r.fields:
        if f.missing_in_matches is not None and f.missing_in_matches >= MISSING_WARN:
            w.append(
                f"field {f.field!r} is missing in {f.missing_in_matches:.0%} of labelled matches"
            )
        if f.separation is not None and f.separation < SEPARATION_WARN:
            w.append(
                f"field {f.field!r} barely separates matches from non-matches "
                f"(mean similarity difference {f.separation:.3f}); review its weight"
            )
        if (
            f.best_f1_without is not None
            and configured_f1 is not None
            and f.best_f1_without > configured_f1 + 1e-9
        ):
            w.append(
                f"removing field {f.field!r} improves best F1 "
                f"({configured_f1:.3f} -> {f.best_f1_without:.3f})"
            )
    w.append(
        "in-sample review: confirm on held-out, entity-disjoint labels before binding a "
        "DecisionPolicy to this fingerprint"
    )
    return MatcherReview(
        r.fingerprint,
        r.missing_policy,
        r.labelled_pairs,
        r.candidate_pairs,
        r.labelled_in_candidates,
        r.missed_by_blocking,
        r.policies,
        r.fields,
        tuple(w),
    )
