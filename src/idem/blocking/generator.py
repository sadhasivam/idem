"""Candidate generation: union of blocking rules with provenance and statistics.

* Link mode (``generate(left, right)``): pairs are (left record, right record).
* Dedupe mode (``generate(records)``): pairs are unordered, stored with ``left < right``;
  self-pairs are excluded.
* Every candidate keeps all rule ids that proposed it.
* Oversized blocks (more than ``max_block_size`` records) are either an error
  (``oversized="error"``, default) or skipped **and reported** in ``stats.skipped_blocks``
  (``oversized="skip"``). Candidates are never dropped silently.
* ``max_candidates`` bounds memory; exceeding it raises :class:`CandidateLimitError`.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from typing import Literal

from idem.blocking.rules import BlockingRule, SortedNeighborhood
from idem.contracts.linkage import CandidatePair, Record, RecordKey
from idem.errors import ConfigurationError, IdemError, InputValueError

HISTOGRAM_BUCKETS = ((1, 1), (2, 2), (3, 5), (6, 10), (11, 50), (51, 100), (101, None))


class CandidateLimitError(IdemError, RuntimeError):
    """Candidate count exceeded ``max_candidates``."""


class OversizedBlockError(IdemError, RuntimeError):
    """A block exceeded ``max_block_size`` under ``oversized="error"``."""

    def __init__(self, rule_id: str, size: int) -> None:
        self.rule_id = rule_id
        self.size = size
        super().__init__(f"block of {size} records under rule {rule_id} exceeds max_block_size")


@dataclass(frozen=True, slots=True)
class SkippedBlock:
    rule_id: str
    key: str
    records: int
    potential_pairs: int


@dataclass
class RuleStats:
    rule_id: str
    blocks: int = 0
    pairs_generated: int = 0
    unique_pairs: int = 0
    exclusive_pairs: int = 0
    records_without_key: int = 0
    largest_block: int = 0
    block_sizes: Counter[int] = field(default_factory=Counter)

    def histogram(self) -> list[tuple[str, int]]:
        out = []
        for low, high in HISTOGRAM_BUCKETS:
            label = f"{low}" if low == high else (f"{low}-{high}" if high else f">{low - 1}")
            count = sum(
                c
                for size, c in self.block_sizes.items()
                if size >= low and (high is None or size <= high)
            )
            out.append((label, count))
        return out


@dataclass
class CandidateStats:
    mode: Literal["link", "dedupe"]
    left_records: int
    right_records: int
    total_possible_pairs: int
    unique_candidates: int
    rules: list[RuleStats]
    skipped_blocks: list[SkippedBlock]

    @property
    def reduction_ratio(self) -> float:
        if self.total_possible_pairs == 0:
            return 0.0
        return 1.0 - self.unique_candidates / self.total_possible_pairs


@dataclass
class CandidateSet:
    pairs: list[CandidatePair]
    stats: CandidateStats

    def __len__(self) -> int:
        return len(self.pairs)

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self.pairs)


class CandidateGenerator:
    def __init__(
        self,
        rules: Sequence[BlockingRule],
        *,
        max_block_size: int = 1_000,
        oversized: Literal["error", "skip"] = "error",
        max_candidates: int = 1_000_000,
    ) -> None:
        if not rules:
            raise ConfigurationError("at least one blocking rule is required")
        ids = [r.rule_id for r in rules]
        if len(ids) != len(set(ids)):
            raise ConfigurationError("duplicate blocking rules")
        if oversized not in ("error", "skip"):
            raise ConfigurationError("oversized must be 'error' or 'skip'")
        if max_block_size < 2 or max_candidates < 1:
            raise ConfigurationError("max_block_size must be >= 2 and max_candidates >= 1")
        self.rules = tuple(rules)
        self.max_block_size = max_block_size
        self.oversized = oversized
        self.max_candidates = max_candidates

    def generate(
        self, left: Sequence[Record], right: Sequence[Record] | None = None
    ) -> CandidateSet:
        mode: Literal["link", "dedupe"] = "dedupe" if right is None else "link"
        left_list = _unique(left)
        right_list = _unique(right) if right is not None else []
        if mode == "link":
            overlap = {r.key for r in left_list} & {r.key for r in right_list}
            if overlap:
                raise InputValueError(
                    "left and right datasets share record keys; use distinct sources"
                )
        found: dict[tuple[RecordKey, RecordKey], set[str]] = defaultdict(set)
        skipped: list[SkippedBlock] = []
        rule_stats = []
        for rule in self.rules:
            stats = RuleStats(rule.rule_id)
            rule_pairs: set[tuple[RecordKey, RecordKey]] = set()
            if isinstance(rule, SortedNeighborhood):
                self._sorted_neighborhood(rule, left_list, right_list, mode, stats, rule_pairs)
            else:
                self._keyed(rule, left_list, right_list, mode, stats, rule_pairs, skipped)
            for pair in rule_pairs:
                found[pair].add(rule.rule_id)
                if len(found) > self.max_candidates:
                    raise CandidateLimitError(f"more than {self.max_candidates} candidates")
            stats.unique_pairs = len(rule_pairs)
            rule_stats.append(stats)
        for ids in found.values():
            if len(ids) == 1:
                only = next(iter(ids))
                next(s for s in rule_stats if s.rule_id == only).exclusive_pairs += 1
        order = {r.rule_id: i for i, r in enumerate(self.rules)}
        pairs = [
            CandidatePair(a, b, tuple(sorted(ids, key=order.__getitem__)))
            for (a, b), ids in sorted(found.items())
        ]
        n, m = len(left_list), len(right_list)
        total = n * m if mode == "link" else n * (n - 1) // 2
        return CandidateSet(
            pairs, CandidateStats(mode, n, m, total, len(pairs), rule_stats, skipped)
        )

    # -- internals -----------------------------------------------------------

    def _keyed(self, rule, left, right, mode, stats, out, skipped) -> None:  # type: ignore[no-untyped-def]
        def index(records: Iterable[Record]) -> dict[str, list[RecordKey]]:
            table: dict[str, list[RecordKey]] = defaultdict(list)
            for record in records:
                keys = rule.keys(record)
                if not keys:
                    stats.records_without_key += 1
                for key in keys:
                    table[key].append(record.key)
            return table

        left_index = index(left)
        right_index = index(right) if mode == "link" else {}
        keys = (
            sorted(left_index.keys() & right_index.keys()) if mode == "link" else sorted(left_index)
        )
        for key in keys:
            lk = left_index[key]
            rk = right_index.get(key, [])
            size = len(lk) + len(rk)
            potential = len(lk) * len(rk) if mode == "link" else len(lk) * (len(lk) - 1) // 2
            if potential == 0:
                continue
            if size > self.max_block_size:
                if self.oversized == "error":
                    raise OversizedBlockError(rule.rule_id, size)
                skipped.append(SkippedBlock(rule.rule_id, key, size, potential))
                continue
            stats.blocks += 1
            stats.block_sizes[size] += 1
            stats.largest_block = max(stats.largest_block, size)
            stats.pairs_generated += potential
            if mode == "link":
                out.update((a, b) for a in lk for b in rk)
            else:
                out.update((min(a, b), max(a, b)) for a, b in combinations(lk, 2))

    def _sorted_neighborhood(self, rule, left, right, mode, stats, out) -> None:  # type: ignore[no-untyped-def]
        entries = []
        for side, records in (("L", left), ("R", right)):
            for record in records:
                key = rule.sort_key(record)
                if key is None:
                    stats.records_without_key += 1
                    continue
                entries.append((key, record.key, side))
        entries.sort(key=lambda e: (e[0], e[1]))
        for i, (_, key_a, side_a) in enumerate(entries):
            for _, key_b, side_b in entries[i + 1 : i + rule.window]:
                if mode == "link":
                    if side_a == side_b:
                        continue
                    pair = (key_a, key_b) if side_a == "L" else (key_b, key_a)
                else:
                    pair = (min(key_a, key_b), max(key_a, key_b))
                stats.pairs_generated += 1
                out.add(pair)
        stats.blocks = max(0, len(entries) - 1)


def _unique(records: Sequence[Record] | None) -> list[Record]:
    out = list(records or [])
    keys = [r.key for r in out]
    if len(keys) != len(set(keys)):
        raise InputValueError("duplicate record keys in dataset")
    return out


def blocking_recall(
    candidates: CandidateSet | Iterable[CandidatePair],
    true_pairs: Iterable[tuple[RecordKey, RecordKey]],
    *,
    dedupe: bool = False,
) -> float | None:
    """Share of labelled true pairs present among candidates; ``None`` if no labels."""

    def canon(a: RecordKey, b: RecordKey) -> tuple[RecordKey, RecordKey]:
        return (min(a, b), max(a, b)) if dedupe else (a, b)

    truth = {canon(a, b) for a, b in true_pairs}
    if not truth:
        return None
    found = {canon(p.left, p.right) for p in candidates}
    return len(truth & found) / len(truth)
