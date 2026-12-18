"""Bridge from decisions to resolution edges (0.4): explicit score selection, no clustering.

Only ``ACCEPT`` decisions become edges by default. ``REVIEW`` pairs are excluded unless
``include_review=True`` is passed, and the number excluded is reported. A set of scores must share
one score type and one configuration fingerprint. Match weights (log likelihood ratios)
are not accepted: :class:`~idem.resolution.Edge` only represents scores in [0, 1].
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from idem.errors import ConfigurationError
from idem.matching.decision import Decision, DecisionPolicy
from idem.matching.engine import ScoredPair
from idem.resolution.resolver import Edge


@dataclass(frozen=True, slots=True)
class DecisionEdges:
    edges: tuple[Edge, ...]
    score_type: str | None
    config_fingerprint: str | None
    counts: Mapping[str, int]
    review_excluded: int


def decisions_to_edges(
    scored: Iterable[ScoredPair],
    policy: DecisionPolicy,
    *,
    include_review: bool = False,
) -> DecisionEdges:
    items = list(scored)
    if not items:
        return DecisionEdges((), None, None, {d.value: 0 for d in Decision}, 0)
    score_types = {s.score_type for s in items}
    fingerprints = {s.config_fingerprint for s in items}
    if len(score_types) != 1 or len(fingerprints) != 1:
        raise ConfigurationError(
            "scores must come from one score type and one configuration to form resolution edges"
        )
    counts: Counter[str] = Counter()
    edges: list[Edge] = []
    review_excluded = 0
    for item in items:
        decision = policy.decide_pair(item)
        counts[decision.value] += 1
        if item.score is None:
            continue
        if decision is Decision.ACCEPT or (include_review and decision is Decision.REVIEW):
            edges.append(Edge.of(item.left, item.right, item.score))
        elif decision is Decision.REVIEW:
            review_excluded += 1
    full = {d.value: counts.get(d.value, 0) for d in Decision}
    return DecisionEdges(
        tuple(edges),
        next(iter(score_types)),
        next(iter(fingerprints)),
        full,
        review_excluded,
    )
