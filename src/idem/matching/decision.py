"""Explicit, caller-chosen decision bands. Thresholds are policy, not calibrated probabilities."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from idem.errors import ConfigurationError


class Decision(StrEnum):
    ACCEPT = "ACCEPT"
    REVIEW = "REVIEW"
    REJECT = "REJECT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


@dataclass(frozen=True, slots=True)
class DecisionPolicy:
    """score ≥ accept -> ACCEPT; review ≤ score < accept -> REVIEW; else REJECT;
    None -> INSUFFICIENT_EVIDENCE."""

    accept: float
    review: float | None = None

    def __post_init__(self) -> None:
        for value in (self.accept, self.review):
            if value is not None and (not math.isfinite(value) or not 0.0 <= value <= 1.0):
                raise ConfigurationError("thresholds must be in [0, 1]")
        if self.review is not None and self.review > self.accept:
            raise ConfigurationError("review threshold must be <= accept threshold")

    def decide(self, score: float | None) -> Decision:
        if score is None:
            return Decision.INSUFFICIENT_EVIDENCE
        if score >= self.accept:
            return Decision.ACCEPT
        if self.review is not None and score >= self.review:
            return Decision.REVIEW
        return Decision.REJECT
