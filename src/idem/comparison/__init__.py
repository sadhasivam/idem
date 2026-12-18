"""Comparison levels and vectors (0.4): ordered categorical evidence per field pair.

Levels are not probabilities. Feed the vectors to :mod:`idem.probabilistic` for Fellegi–Sunter
scoring, or use them as-is for rule-based review.
"""

from idem.comparison.comparator import Comparator, ComparisonVector
from idem.comparison.spec import (
    MISSING_LEVEL,
    SPEC_SCHEMA,
    AtLeast,
    Between,
    ComparisonFunction,
    ComparisonSpec,
    Custom,
    CustomFunction,
    Exact,
    Level,
    Predicate,
)

__all__ = [
    "MISSING_LEVEL",
    "SPEC_SCHEMA",
    "AtLeast",
    "Between",
    "Comparator",
    "ComparisonFunction",
    "ComparisonSpec",
    "ComparisonVector",
    "Custom",
    "CustomFunction",
    "Exact",
    "Level",
    "Predicate",
]
