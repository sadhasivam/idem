"""Blocking and candidate generation (0.3)."""

from idem.blocking.generator import (
    CandidateGenerator,
    CandidateLimitError,
    CandidateSet,
    CandidateStats,
    OversizedBlockError,
    RuleStats,
    SkippedBlock,
    blocking_recall,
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
]
