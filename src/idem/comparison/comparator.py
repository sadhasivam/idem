"""Comparison vectors: one ordered level per comparison for a record pair (0.4).

A :class:`Comparator` is an immutable, ordered tuple of :class:`ComparisonSpec`. Its
``fingerprint`` is derived from the declarative description (algorithm ids and versions,
parameters, field names, preprocessing and level predicates), so any change to the comparison
changes the fingerprint and the models and decisions bound to it.

Vectors carry record keys, level ids and the fingerprint. The underlying similarity values are
included only when the caller asks for them (``include_similarity=True``) and are then
evidence, not probabilities. Raw field values never appear in a vector.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

from idem.comparison.spec import MISSING_LEVEL, SPEC_SCHEMA, ComparisonSpec
from idem.contracts.linkage import CandidatePair, Record, RecordKey
from idem.errors import ConfigurationError


@dataclass(frozen=True, slots=True)
class ComparisonVector:
    left: RecordKey
    right: RecordKey
    levels: tuple[str, ...]
    comparator: str
    similarities: tuple[float | None, ...] | None = None

    def level(self, index: int) -> str:
        return self.levels[index]

    def __repr__(self) -> str:
        return (
            f"ComparisonVector({self.left!s}, {self.right!s}, levels={self.levels!r}, "
            f"comparator={self.comparator!r})"
        )


class Comparator:
    """Immutable comparison configuration. Stateless; safe to share across threads."""

    __slots__ = ("_fingerprint", "_specs")
    _specs: tuple[ComparisonSpec, ...]
    _fingerprint: str

    def __init__(self, specs: Sequence[ComparisonSpec]) -> None:
        if not specs:
            raise ConfigurationError("a Comparator needs at least one ComparisonSpec")
        names = [spec.name for spec in specs]
        if len(set(names)) != len(names):
            raise ConfigurationError("comparison names must be unique")
        object.__setattr__(self, "_specs", tuple(specs))
        blob = json.dumps(
            {"schema": SPEC_SCHEMA, "comparisons": self.describe()},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        object.__setattr__(self, "_fingerprint", "cmp1-" + hashlib.sha256(blob).hexdigest()[:16])

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("Comparator is immutable; build a new Comparator")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("Comparator is immutable; build a new Comparator")

    def __repr__(self) -> str:
        return f"Comparator(fingerprint={self._fingerprint!r}, comparisons={len(self._specs)})"

    @property
    def specs(self) -> tuple[ComparisonSpec, ...]:
        return self._specs

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(spec.name for spec in self._specs)

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    def describe(self) -> list[dict[str, object]]:
        return [spec.describe() for spec in self._specs]

    def compare_pair(
        self, left: Record, right: Record, *, include_similarity: bool = False
    ) -> ComparisonVector:
        levels: list[str] = []
        sims: list[float | None] = []
        for spec in self._specs:
            lv = left.get(spec.field or spec.name)
            rv = right.get(spec.right_field or spec.field or spec.name)
            if lv is None or rv is None:
                levels.append(MISSING_LEVEL)
                sims.append(None)
                continue
            level_id, value = spec.level_of(lv, rv)
            if include_similarity and spec.is_similarity and value is None:
                value = spec.value(lv, rv)
            levels.append(level_id)
            sims.append(value if include_similarity and spec.is_similarity else None)
        return ComparisonVector(
            left.key,
            right.key,
            tuple(levels),
            self._fingerprint,
            tuple(sims) if include_similarity else None,
        )

    def compare(
        self,
        candidates: Iterable[CandidatePair],
        records: Mapping[RecordKey, Record],
        *,
        include_similarity: bool = False,
    ) -> Iterator[ComparisonVector]:
        """Vectors for candidate pairs, lazily and in candidate order."""
        for pair in candidates:
            try:
                left, right = records[pair.left], records[pair.right]
            except KeyError as exc:
                raise ConfigurationError(
                    f"candidate refers to unknown record {exc.args[0]!s}"
                ) from None
            yield self.compare_pair(left, right, include_similarity=include_similarity)
