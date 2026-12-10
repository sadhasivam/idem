"""Blocking and candidate generation (0.3)."""

from idem.blocking.generator import (
    BlockingEvaluation,
    CandidateGenerator,
    CandidateLimitError,
    CandidateSet,
    CandidateStats,
    OversizedBlockError,
    RuleStats,
    SkippedBlock,
    blocking_recall,
    diagnose_miss,
    evaluate_blocking,
)
from idem.blocking.rules import (
    BlockingRule,
    CompositeBlock,
    ExactBlock,
    InvertedIndexBlock,
    PhoneticBlock,
    PrefixBlock,
    SortedNeighborhood,
)

__all__ = [
    "BlockingEvaluation",
    "BlockingRule",
    "CandidateGenerator",
    "CandidateLimitError",
    "CandidateSet",
    "CandidateStats",
    "CompositeBlock",
    "ExactBlock",
    "InvertedIndexBlock",
    "OversizedBlockError",
    "PhoneticBlock",
    "PrefixBlock",
    "RuleStats",
    "SkippedBlock",
    "SortedNeighborhood",
    "blocking_recall",
    "diagnose_miss",
    "evaluate_blocking",
]
