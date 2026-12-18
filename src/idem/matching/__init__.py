"""Matching (0.3): weighted similarity, deterministic rules, explicit decision bands."""

from idem.matching.decision import Decision, DecisionPolicy
from idem.matching.engine import MatchingEngine, ScoredPair
from idem.matching.review import FieldReview, MatcherReview, PolicyReview, review_matcher
from idem.matching.rules import Condition, DeterministicMatcher, DeterministicRule, RuleOutcome
from idem.matching.weighted import (
    MODEL_VERSION,
    FieldComparison,
    FieldContribution,
    Matcher,
    MatchResult,
    PairScore,
    top_k_per_left,
)

__all__ = [
    "MODEL_VERSION",
    "Condition",
    "Decision",
    "DecisionPolicy",
    "DeterministicMatcher",
    "DeterministicRule",
    "FieldComparison",
    "FieldContribution",
    "FieldReview",
    "MatchResult",
    "Matcher",
    "MatcherReview",
    "MatchingEngine",
    "PairScore",
    "PolicyReview",
    "RuleOutcome",
    "ScoredPair",
    "review_matcher",
    "top_k_per_left",
]
