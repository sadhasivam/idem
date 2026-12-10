"""Weighted-similarity matching (0.3). Model version ``weighted-similarity/1``.

score = Σ wᵢ·sᵢ / D over compared fields, where sᵢ ∈ [0, 1] comes from a registered
similarity algorithm and D (the *effective denominator*) depends on the missing policy:

* ``renormalize`` - fields missing on either side are skipped; D = Σ weights of compared
  fields. If D / Σ all weights < ``min_weight_fraction`` -> INSUFFICIENT_EVIDENCE.
* ``penalize``    - a missing field contributes sᵢ = 0; D = Σ all weights.
* ``abstain``     - any missing field -> INSUFFICIENT_EVIDENCE.

The score is a weighted similarity, **not** a match weight or calibrated probability.

``Matcher.fingerprint`` identifies the exact configuration (model version, fields, algorithm
ids and versions, parameters, weights, preprocessing, missing policy, min_weight_fraction).
Every :class:`PairScore` carries it, so a decision policy can be bound to a configuration that
was reviewed against labelled data (:mod:`idem.matching.review`).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from idem.algorithms import REGISTRY, AlgorithmRegistry, ConfiguredAlgorithm
from idem.blocking import CandidateGenerator, CandidateSet
from idem.blocking.rules import BlockingRule
from idem.contracts.linkage import CandidatePair, Record, RecordKey
from idem.errors import ConfigurationError, InputValueError
from idem.text.normalize import collapse_whitespace, fold_diacritics

MODEL_VERSION = "weighted-similarity/1"
MissingPolicy = Literal["renormalize", "penalize", "abstain"]
Preprocess = Literal["none", "casefold", "casefold_fold_diacritics"]


def preprocess(value: str, mode: Preprocess) -> str:
    if mode == "none":
        return value
    value = collapse_whitespace(unicodedata.normalize("NFC", value)).casefold()
    return fold_diacritics(value) if mode == "casefold_fold_diacritics" else value


@dataclass(frozen=True, slots=True)
class FieldComparison:
    field: str
    algorithm: str
    weight: float = 1.0
    params: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    right_field: str | None = None
    preprocess: Preprocess = "casefold"

    def __post_init__(self) -> None:
        if not isinstance(self.field, str) or not self.field:
            raise ConfigurationError("FieldComparison.field must be a non-empty str")
        if (
            isinstance(self.weight, bool)
            or not isinstance(self.weight, (int, float))
            or not math.isfinite(self.weight)
            or self.weight <= 0
        ):
            raise ConfigurationError(f"weight for {self.field!r} must be a finite number > 0")
        if self.preprocess not in ("none", "casefold", "casefold_fold_diacritics"):
            raise ConfigurationError("invalid preprocess mode")
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))


@dataclass(frozen=True, slots=True)
class FieldContribution:
    field: str
    algorithm: str
    algorithm_version: str
    params: Mapping[str, Any]
    weight: float
    similarity: float | None
    contribution: float
    missing: Literal["left", "right", "both"] | None


@dataclass(frozen=True, slots=True)
class PairScore:
    left: RecordKey
    right: RecordKey
    score: float | None
    status: Literal["SCORED", "INSUFFICIENT_EVIDENCE"]
    contributions: tuple[FieldContribution, ...]
    effective_denominator: float
    score_type: str = "weighted_similarity"
    model_version: str = MODEL_VERSION
    rules: tuple[str, ...] = ()
    config_fingerprint: str | None = None

    def sort_key(self) -> tuple[float, RecordKey, RecordKey]:
        return (-(self.score if self.score is not None else -1.0), self.left, self.right)


class Matcher:
    """Weighted-similarity matcher. Immutable: the configuration cannot change after
    construction, so ``fingerprint`` always describes the behaviour. Derive variants with
    :meth:`with_missing_policy` / :meth:`without_field` (new instance, new fingerprint)."""

    __slots__ = (
        "_comparisons",
        "_configured",
        "_fingerprint",
        "_min_weight_fraction",
        "_missing_policy",
        "_registry",
        "_total_weight",
    )
    _comparisons: tuple[FieldComparison, ...]
    _configured: tuple[tuple[FieldComparison, ConfiguredAlgorithm], ...]
    _fingerprint: str
    _min_weight_fraction: float
    _missing_policy: MissingPolicy
    _registry: AlgorithmRegistry
    _total_weight: float

    def __init__(
        self,
        comparisons: Sequence[FieldComparison],
        *,
        missing_policy: MissingPolicy = "renormalize",
        min_weight_fraction: float = 0.5,
        registry: AlgorithmRegistry | None = None,
    ) -> None:
        if not comparisons:
            raise ConfigurationError("at least one FieldComparison is required")
        if missing_policy not in ("renormalize", "penalize", "abstain"):
            raise ConfigurationError("missing_policy must be renormalize, penalize or abstain")
        if not 0.0 <= min_weight_fraction <= 1.0:
            raise ConfigurationError("min_weight_fraction must be in [0, 1]")
        registry = registry or REGISTRY
        configured: list[tuple[FieldComparison, ConfiguredAlgorithm]] = []
        for comparison in comparisons:
            try:
                algorithm = registry.create(comparison.algorithm, **dict(comparison.params))
            except KeyError as exc:
                raise ConfigurationError(str(exc)) from None
            if not algorithm.spec.is_pairwise_similarity:
                raise ConfigurationError(
                    f"{algorithm.spec.id} is not a [0, 1] pairwise similarity; "
                    "distances and encoders "
                    "cannot be weighted directly"
                )
            configured.append((comparison, algorithm))
        init = object.__setattr__
        init(self, "_registry", registry)
        init(self, "_configured", tuple(configured))
        init(self, "_comparisons", tuple(comparisons))
        init(self, "_missing_policy", missing_policy)
        init(self, "_min_weight_fraction", float(min_weight_fraction))
        init(self, "_total_weight", float(sum(c.weight for c in comparisons)))
        init(self, "_fingerprint", self._compute_fingerprint())

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("Matcher configuration is immutable; build a new Matcher")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("Matcher configuration is immutable; build a new Matcher")

    @property
    def comparisons(self) -> tuple[FieldComparison, ...]:
        return self._comparisons

    @property
    def missing_policy(self) -> MissingPolicy:
        return self._missing_policy

    @property
    def min_weight_fraction(self) -> float:
        return self._min_weight_fraction

    @property
    def total_weight(self) -> float:
        return self._total_weight

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    def __repr__(self) -> str:
        return f"Matcher(fingerprint={self._fingerprint!r}, fields={len(self._comparisons)})"

    def _compute_fingerprint(self) -> str:
        """``wsim1-`` + 16 hex chars of SHA-256 over the canonical JSON configuration."""
        config = {
            "model_version": MODEL_VERSION,
            "missing_policy": self.missing_policy,
            "min_weight_fraction": self.min_weight_fraction,
            "comparisons": [
                {
                    "field": c.field,
                    "right_field": c.right_field,
                    "algorithm": a.spec.id,
                    "algorithm_version": a.spec.version,
                    "params": {k: repr(v) for k, v in sorted(dict(a.params).items())},
                    "weight": float(c.weight),
                    "preprocess": c.preprocess,
                }
                for c, a in self._configured
            ],
        }
        blob = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return "wsim1-" + hashlib.sha256(blob).hexdigest()[:16]

    def with_missing_policy(self, missing_policy: MissingPolicy) -> Matcher:
        return Matcher(
            self.comparisons,
            missing_policy=missing_policy,
            min_weight_fraction=self.min_weight_fraction,
            registry=self._registry,
        )

    def without_field(self, field: str) -> Matcher:
        kept = [c for c in self.comparisons if c.field != field]
        return Matcher(
            kept,
            missing_policy=self.missing_policy,
            min_weight_fraction=self.min_weight_fraction,
            registry=self._registry,
        )

    def compare_pair(
        self, left: Record, right: Record, *, rules: tuple[str, ...] = ()
    ) -> PairScore:
        contributions = []
        numerator = 0.0
        denominator = 0.0
        insufficient = False
        for comparison, algorithm in self._configured:
            lv = left.get(comparison.field)
            rv = right.get(comparison.right_field or comparison.field)
            missing: Literal["left", "right", "both"] | None = (
                "both"
                if lv is None and rv is None
                else "left"
                if lv is None
                else "right"
                if rv is None
                else None
            )
            sim: float | None = None
            if missing is None:
                assert lv is not None
                assert rv is not None
                sim = float(
                    algorithm(
                        preprocess(lv, comparison.preprocess), preprocess(rv, comparison.preprocess)
                    )
                )
                denominator += comparison.weight
                numerator += comparison.weight * sim
            elif self.missing_policy == "penalize":
                denominator += comparison.weight
            elif self.missing_policy == "abstain":
                insufficient = True
            contributions.append(
                FieldContribution(
                    comparison.field,
                    algorithm.spec.id,
                    algorithm.spec.version,
                    algorithm.params,
                    comparison.weight,
                    sim,
                    (comparison.weight * sim) if sim is not None else 0.0,
                    missing,
                )
            )
        if (
            self.missing_policy == "renormalize"
            and denominator / self.total_weight < self.min_weight_fraction
        ):
            insufficient = True
        if insufficient or denominator == 0:
            return PairScore(
                left.key,
                right.key,
                None,
                "INSUFFICIENT_EVIDENCE",
                tuple(contributions),
                denominator,
                rules=rules,
                config_fingerprint=self.fingerprint,
            )
        return PairScore(
            left.key,
            right.key,
            numerator / denominator,
            "SCORED",
            tuple(contributions),
            denominator,
            rules=rules,
            config_fingerprint=self.fingerprint,
        )

    def iter_scores(
        self,
        candidates: Iterable[CandidatePair],
        records: Mapping[RecordKey, Record],
        *,
        min_score: float | None = None,
    ) -> Iterator[PairScore]:
        """Score candidates lazily, in candidate order (streaming; nothing is retained).

        With ``min_score``, only SCORED pairs with ``score >= min_score`` are yielded (for example
        resolution edges). Memory is then bounded by what the caller keeps, not by the
        candidate count.
        """
        if min_score is not None and not 0.0 <= min_score <= 1.0:
            raise ConfigurationError("min_score must be in [0, 1]")
        for pair in candidates:
            try:
                left, right = records[pair.left], records[pair.right]
            except KeyError as exc:
                raise InputValueError(
                    f"candidate refers to unknown record {exc.args[0]!s}"
                ) from None
            result = self.compare_pair(left, right, rules=pair.rules)
            if min_score is None or (result.score is not None and result.score >= min_score):
                yield result

    def score(
        self, candidates: Iterable[CandidatePair], records: Mapping[RecordKey, Record]
    ) -> list[PairScore]:
        """Score candidate pairs; output sorted by score desc, then left key, then right key.

        Materializes every :class:`PairScore` (with per-field contributions). For large candidate
        sets prefer :meth:`iter_scores`.
        """
        out = list(self.iter_scores(candidates, records))
        out.sort(key=PairScore.sort_key)
        return out

    def match(
        self,
        left: Sequence[Record],
        right: Sequence[Record] | None = None,
        *,
        blocking: Sequence[BlockingRule] | CandidateGenerator,
        threshold: float | None = None,
        top_k: int | None = None,
    ) -> MatchResult:
        generator = (
            blocking if isinstance(blocking, CandidateGenerator) else CandidateGenerator(blocking)
        )
        candidates = generator.generate(left, right)
        records = {r.key: r for r in [*left, *(right or [])]}
        scores = self.score(candidates, records)
        if threshold is not None:
            scores = [s for s in scores if s.score is not None and s.score >= threshold]
        if top_k is not None:
            scores = top_k_per_left(scores, top_k)
        return MatchResult(candidates, scores)


@dataclass
class MatchResult:
    candidates: CandidateSet
    scores: list[PairScore]


def top_k_per_left(scores: Sequence[PairScore], k: int) -> list[PairScore]:
    """Keep the ``k`` best scored pairs per left record; ties broken by right key.

    Unscored pairs are dropped.
    """
    if k < 1:
        raise ConfigurationError("k must be >= 1")
    kept: dict[RecordKey, int] = {}
    out = []
    for s in sorted((s for s in scores if s.score is not None), key=PairScore.sort_key):
        if kept.get(s.left, 0) < k:
            kept[s.left] = kept.get(s.left, 0) + 1
            out.append(s)
    return out
