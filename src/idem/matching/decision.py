"""Explicit, caller-chosen decision bands. Thresholds are policy, not calibrated probabilities."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from idem.errors import ConfigurationError


class Decision(StrEnum):
    ACCEPT = "ACCEPT"
    REVIEW = "REVIEW"
    REJECT = "REJECT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class _Scored(Protocol):
    @property
    def score(self) -> float | None: ...
    @property
    def config_fingerprint(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class DecisionPolicy:
    """score ≥ accept -> ACCEPT; review ≤ score < accept -> REVIEW; else REJECT;
    None -> INSUFFICIENT_EVIDENCE.

    ``reviewed_fingerprint`` binds the policy to a matcher configuration that was reviewed
    against labelled data (``MatcherReview.fingerprint``). :meth:`decide_pair` then refuses
    scores produced by any other configuration (changed weights, fields, algorithms, missing
    policy). Without it the thresholds are unreviewed caller policy.
    """

    accept: float
    review: float | None = None
    reviewed_fingerprint: str | None = None

    def __post_init__(self) -> None:
        for value in (self.accept, self.review):
            if value is not None and (not math.isfinite(value) or not 0.0 <= value <= 1.0):
                raise ConfigurationError("thresholds must be in [0, 1]")
        if self.review is not None and self.review > self.accept:
            raise ConfigurationError("review threshold must be <= accept threshold")

    @property
    def reviewed(self) -> bool:
        return self.reviewed_fingerprint is not None

    def decide_pair(self, pair: _Scored) -> Decision:
        """Decide a scored pair, enforcing the reviewed configuration when one is bound."""
        if self.reviewed_fingerprint is not None and (
            pair.config_fingerprint != self.reviewed_fingerprint
        ):
            raise ConfigurationError(
                "score was produced by a matcher configuration that differs from the reviewed "
                "one; review the new weights and missing policy against labelled data"
            )
        return self.decide(pair.score)

    def decide(self, score: float | None) -> Decision:
        if score is None:
            return Decision.INSUFFICIENT_EVIDENCE
        if score >= self.accept:
            return Decision.ACCEPT
        if self.review is not None and score >= self.review:
            return Decision.REVIEW
        return Decision.REJECT
