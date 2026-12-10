"""Deterministic matching rules (0.3): every condition of a rule must hold; reasons are returned."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from idem.algorithms import REGISTRY
from idem.contracts.linkage import Record, RecordKey
from idem.errors import ConfigurationError
from idem.matching.weighted import Preprocess, preprocess


@dataclass(frozen=True, slots=True)
class Condition:
    field: str
    algorithm: str = "similarity.exact"
    min_similarity: float = 1.0
    params: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    preprocess: Preprocess = "casefold"


@dataclass(frozen=True, slots=True)
class DeterministicRule:
    name: str
    conditions: tuple[Condition, ...]

    def __post_init__(self) -> None:
        if not self.name or not self.conditions:
            raise ConfigurationError("a rule needs a name and at least one condition")


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    left: RecordKey
    right: RecordKey
    matched_rules: tuple[str, ...]
    reasons: tuple[str, ...]

    @property
    def matched(self) -> bool:
        return bool(self.matched_rules)


class DeterministicMatcher:
    """Missing values never satisfy a condition."""

    def __init__(self, rules: Sequence[DeterministicRule]) -> None:
        if not rules:
            raise ConfigurationError("at least one rule is required")
        self.rules = tuple(rules)
        self._algorithms = {}
        for rule in rules:
            for cond in rule.conditions:
                algo = REGISTRY.create(cond.algorithm, **dict(cond.params))
                if not algo.spec.is_pairwise_similarity:
                    raise ConfigurationError(f"{algo.spec.id} is not a [0, 1] similarity")
                self._algorithms[(rule.name, cond.field, cond.algorithm)] = algo

    def evaluate(self, left: Record, right: Record) -> RuleOutcome:
        matched, reasons = [], []
        for rule in self.rules:
            ok = True
            for cond in rule.conditions:
                lv, rv = left.get(cond.field), right.get(cond.field)
                if lv is None or rv is None:
                    ok = False
                    reasons.append(f"{rule.name}: {cond.field} missing")
                    break
                sim = self._algorithms[(rule.name, cond.field, cond.algorithm)](
                    preprocess(lv, cond.preprocess), preprocess(rv, cond.preprocess)
                )
                if sim < cond.min_similarity:
                    ok = False
                    reasons.append(
                        f"{rule.name}: {cond.field} {cond.algorithm} "
                        f"{sim:.3f} < {cond.min_similarity}"
                    )
                    break
            if ok:
                matched.append(rule.name)
                reasons.append(f"{rule.name}: all {len(rule.conditions)} conditions met")
        return RuleOutcome(left.key, right.key, tuple(matched), tuple(reasons))
