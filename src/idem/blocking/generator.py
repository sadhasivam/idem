"""Candidate generation: union of blocking rules with provenance and statistics.

* Link mode (``generate(left, right)``): pairs are (left record, right record).
* Dedupe mode (``generate(records)``): pairs are unordered, stored with ``left < right``;
  self-pairs are excluded.
* Every candidate keeps all rule ids that proposed it.
* Oversized blocks (more than ``max_block_size`` records) are either an error
  (``oversized="error"``, default) or skipped **and reported** in ``stats.skipped_blocks``
  (``oversized="skip"``). Candidates are never dropped silently.
* Blocking quality: :func:`evaluate_blocking` reports candidate recall, pair quality, per-rule
  recall and every missed labelled pair with a per-rule reason (``reduction_ratio`` alone hides
  missed matches).
* ``max_candidates`` limits the number of **unique candidate pairs**, not total memory. It is
  enforced while pairs are generated: every rule streams pairs straight into one candidate
  table (pair -> rule bitmask), and a new pair that would exceed the limit raises
  :class:`CandidateLimitError` before it is stored. No per-rule intermediate pair set exists.
  Peak memory is therefore roughly:

  - the candidate table, at most ``max_candidates`` entries;
  - plus each keyed rule's block index, which grows with records × keys emitted per record
    (``InvertedIndexBlock`` emits one key per qualifying token); sorted-neighborhood entries
    grow with records;
  - plus, during final materialization, the sorted key list and the ``CandidatePair`` output
    alongside the table (the table is cleared afterwards). Measured on CPython 3.14 for
    400,000 pairs: table 44 MiB, returned set 25 MiB, peak 72 MiB (about 1.6x the table, 3x
    the result).

  The returned :class:`CandidateSet` holds every pair in memory. Size the limit for that.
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
        # pair -> bitmask of rule indices that proposed it (bit i = self.rules[i]).
        found: dict[tuple[RecordKey, RecordKey], int] = {}
        limit = self.max_candidates
        skipped: list[SkippedBlock] = []
        rule_stats = []
        for index, rule in enumerate(self.rules):
            stats = RuleStats(rule.rule_id)
            bit = 1 << index

            def add(
                pair: tuple[RecordKey, RecordKey], bit: int = bit, rule_id: str = rule.rule_id
            ) -> None:
                mask = found.get(pair)
                if mask is None:
                    if len(found) >= limit:
                        raise CandidateLimitError(
                            f"more than {limit} candidates (limit reached while generating "
                            f"rule {rule_id})"
                        )
                    found[pair] = bit
                elif not mask & bit:
                    found[pair] = mask | bit

            if isinstance(rule, SortedNeighborhood):
                self._sorted_neighborhood(rule, left_list, right_list, mode, stats, add)
            else:
                self._keyed(rule, left_list, right_list, mode, stats, add, skipped)
            rule_stats.append(stats)
        for mask in found.values():
            for i, stats in enumerate(rule_stats):
                if mask >> i & 1:
                    stats.unique_pairs += 1
                    if mask == 1 << i:
                        stats.exclusive_pairs += 1
        ids_for: dict[int, tuple[str, ...]] = {}
        pairs = []
        for a, b in sorted(found):
            mask = found[(a, b)]
            ids = ids_for.get(mask)
            if ids is None:
                ids = ids_for[mask] = tuple(
                    r.rule_id for i, r in enumerate(self.rules) if mask >> i & 1
                )
            pairs.append(CandidatePair(a, b, ids))
        found.clear()
        n, m = len(left_list), len(right_list)
        total = n * m if mode == "link" else n * (n - 1) // 2
        return CandidateSet(
            pairs, CandidateStats(mode, n, m, total, len(pairs), rule_stats, skipped)
        )

    # -- internals -----------------------------------------------------------

    def _keyed(self, rule, left, right, mode, stats, add, skipped) -> None:  # type: ignore[no-untyped-def]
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
                for a in lk:
                    for b in rk:
                        add((a, b))
            else:
                for a, b in combinations(lk, 2):
                    add((a, b) if a < b else (b, a))

    def _sorted_neighborhood(self, rule, left, right, mode, stats, add) -> None:  # type: ignore[no-untyped-def]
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
                add(pair)
        stats.blocks = max(0, len(entries) - 1)


def _unique(records: Sequence[Record] | None) -> list[Record]:
    out = list(records or [])
    keys = [r.key for r in out]
    if len(keys) != len(set(keys)):
        raise InputValueError("duplicate record keys in dataset")
    return out


Pair = tuple[RecordKey, RecordKey]


@dataclass(frozen=True, slots=True)
class BlockingEvaluation:
    """Blocking quality against labelled true pairs (candidate recall, not scoring recall).

    * ``recall`` (pair completeness) = labelled true pairs present among candidates / labelled.
    * ``pair_quality`` = true pairs found / candidates.
    * ``missed_pairs`` lists every labelled pair blocking did not propose; such a pair can never
      be matched downstream. ``missed_reasons`` (when rules and records are supplied) explains,
      per rule, why it was not proposed.
    * ``reduction_ratio`` alone says nothing about missed matches; always read it with recall.
    """

    labelled_pairs: int
    found: int
    candidates: int
    recall: float | None
    pair_quality: float | None
    reduction_ratio: float | None
    rule_recall: dict[str, float | None]
    rule_exclusive_true: dict[str, int]
    skipped_blocks: int
    missed_pairs: tuple[Pair, ...] = field(repr=False)
    missed_reasons: dict[Pair, dict[str, str]] = field(repr=False, default_factory=dict)

    @property
    def missed(self) -> int:
        return len(self.missed_pairs)


def diagnose_miss(
    rule: BlockingRule, a: Record, b: Record, skipped: Sequence[SkippedBlock] = ()
) -> str:
    """Why ``rule`` did not propose the pair (a, b). Returns a short reason, never field values."""
    if isinstance(rule, SortedNeighborhood):
        ka, kb = rule.sort_key(a), rule.sort_key(b)
        if ka is None or kb is None:
            return _missing_side(ka is None, kb is None)
        return "outside the sort window"
    keys_a, keys_b = rule.keys(a), rule.keys(b)
    if not keys_a or not keys_b:
        return _missing_side(not keys_a, not keys_b)
    shared = keys_a & keys_b
    if not shared:
        return "different block keys"
    skipped_keys = {sk.key for sk in skipped if sk.rule_id == rule.rule_id}
    if shared <= skipped_keys:
        return "shared block skipped as oversized"
    return "proposed"


def _missing_side(left: bool, right: bool) -> str:
    side = "both" if left and right else ("left" if left else "right")
    return f"missing key ({side})"


def evaluate_blocking(
    candidates: CandidateSet | Iterable[CandidatePair],
    true_pairs: Iterable[Pair],
    *,
    dedupe: bool = False,
    rules: Sequence[BlockingRule] = (),
    records: Iterable[Record] = (),
) -> BlockingEvaluation:
    """Measure candidate recall and missed matches against labelled pairs."""

    def canon(a: RecordKey, b: RecordKey) -> Pair:
        return (min(a, b), max(a, b)) if dedupe else (a, b)

    truth = sorted({canon(a, b) for a, b in true_pairs})
    proposed: dict[Pair, tuple[str, ...]] = {canon(p.left, p.right): p.rules for p in candidates}
    found = [t for t in truth if t in proposed]
    missed = tuple(t for t in truth if t not in proposed)
    stats = candidates.stats if isinstance(candidates, CandidateSet) else None
    rule_ids = (
        [r.rule_id for r in stats.rules]
        if stats is not None
        else sorted({r for ids in proposed.values() for r in ids})
    )
    per_rule = {rid: 0 for rid in rule_ids}
    exclusive = {rid: 0 for rid in rule_ids}
    for t in found:
        ids = proposed[t]
        for rid in ids:
            per_rule[rid] = per_rule.get(rid, 0) + 1
        if len(ids) == 1:
            exclusive[ids[0]] = exclusive.get(ids[0], 0) + 1
    n = len(truth)
    reasons: dict[Pair, dict[str, str]] = {}
    if rules and missed:
        by_key = {r.key: r for r in records}
        skipped = stats.skipped_blocks if stats is not None else []
        for a, b in missed:
            if a in by_key and b in by_key:
                reasons[(a, b)] = {
                    r.rule_id: diagnose_miss(r, by_key[a], by_key[b], skipped) for r in rules
                }
    return BlockingEvaluation(
        labelled_pairs=n,
        found=len(found),
        candidates=len(proposed),
        recall=len(found) / n if n else None,
        pair_quality=len(found) / len(proposed) if proposed else None,
        reduction_ratio=stats.reduction_ratio if stats is not None else None,
        rule_recall={rid: (c / n if n else None) for rid, c in per_rule.items()},
        rule_exclusive_true=exclusive,
        skipped_blocks=len(stats.skipped_blocks) if stats is not None else 0,
        missed_pairs=missed,
        missed_reasons=reasons,
    )


def blocking_recall(
    candidates: CandidateSet | Iterable[CandidatePair],
    true_pairs: Iterable[tuple[RecordKey, RecordKey]],
    *,
    dedupe: bool = False,
) -> float | None:
    """Share of labelled true pairs present among candidates; ``None`` if no labels.

    See :func:`evaluate_blocking` for missed matches and per-rule recall.
    """
    return evaluate_blocking(candidates, true_pairs, dedupe=dedupe).recall
