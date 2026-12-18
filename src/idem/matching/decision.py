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


#: Score types a DecisionPolicy may be bound to. Match weights are log-likelihood ratios and are
#: refused: a probability threshold must never be applied to a log weight.
SUPPORTED_SCORE_TYPES: tuple[str, ...] = ("weighted_similarity", "fs_posterior_probability")
REFUSED_SCORE_TYPES: dict[str, str] = {
    "fs_match_weight": (
        "a match weight is an unbounded log2 likelihood ratio, not a probability; decide on "
        "fs_posterior_probability"
    ),
}


class _Scored(Protocol):
    @property
    def score(self) -> float | None: ...
    @property
    def score_type(self) -> str: ...
    @property
    def config_fingerprint(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class DecisionPolicy:
    """score ≥ accept -> ACCEPT; review ≤ score < accept -> REVIEW; else REJECT;
    None -> INSUFFICIENT_EVIDENCE.

    ``score_type`` binds the policy to one score type (``weighted_similarity`` or
    ``fs_posterior_probability``); scores of any other type are refused. Match weights
    (``fs_match_weight``) cannot be bound at all.

    ``reviewed_fingerprint`` binds the policy to a matcher configuration that was reviewed
    against labelled data (``MatcherReview.fingerprint``). :meth:`decide_pair` then refuses
    scores produced by any other configuration (changed weights, fields, algorithms, missing
    policy). Without it the thresholds are unreviewed caller policy.
    """

    accept: float
    review: float | None = None
    reviewed_fingerprint: str | None = None
    score_type: str = "weighted_similarity"

    def __post_init__(self) -> None:
        if self.score_type in REFUSED_SCORE_TYPES:
            raise ConfigurationError(REFUSED_SCORE_TYPES[self.score_type])
        if self.score_type not in SUPPORTED_SCORE_TYPES:
            raise ConfigurationError(f"unsupported score type; use one of {SUPPORTED_SCORE_TYPES}")
        for value in (self.accept, self.review):
            if value is not None and (not math.isfinite(value) or not 0.0 <= value <= 1.0):
                raise ConfigurationError("thresholds must be in [0, 1]")
        if self.review is not None and self.review > self.accept:
            raise ConfigurationError("review threshold must be <= accept threshold")

    @property
    def reviewed(self) -> bool:
        return self.reviewed_fingerprint is not None

    def decide_pair(self, pair: _Scored) -> Decision:
        """Decide a scored pair. The score type must match the policy's, and the configuration must
        match the reviewed one when a fingerprint is bound."""
        if pair.score_type != self.score_type:
            raise ConfigurationError(
                f"policy is bound to {self.score_type!r} but the score is {pair.score_type!r}"
            )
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
