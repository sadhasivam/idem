"""Typed matching-engine protocols (0.4). Engines score candidate pairs; decisions stay explicit.

An engine returns scored pairs that carry ``score``, ``score_type``, ``status`` and the
``config_fingerprint`` of the configuration that produced them. Callers bind a
:class:`~idem.matching.DecisionPolicy` to one score type and fingerprint. Built-in engines:

* :class:`idem.matching.Matcher` - weighted similarity (``weighted_similarity``);
* :class:`idem.probabilistic.FellegiSunterEngine` - posterior probability
  (``fs_posterior_probability``).

Custom engines implement the same two members. They are injected as objects; IDEM never loads
engines by name or from configuration.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Protocol

from idem.contracts.linkage import CandidatePair, Record, RecordKey


class ScoredPair(Protocol):
    @property
    def left(self) -> RecordKey: ...

    @property
    def right(self) -> RecordKey: ...

    @property
    def score(self) -> float | None: ...

    @property
    def score_type(self) -> str: ...

    @property
    def status(self) -> str: ...

    @property
    def config_fingerprint(self) -> str | None: ...


class MatchingEngine(Protocol):
    """A scoring engine. ``fingerprint`` identifies the configuration; ``score`` is deterministic
    for a given configuration and input."""

    @property
    def fingerprint(self) -> str: ...

    def score(
        self, candidates: Iterable[CandidatePair], records: Mapping[RecordKey, Record]
    ) -> Sequence[ScoredPair]: ...
