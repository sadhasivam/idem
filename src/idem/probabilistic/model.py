"""Fellegi–Sunter model: scoring with explicit contributions (0.4).

Model version ``fellegi-sunter/1``.

For comparison field ``j`` with observed level ``l``::

    m_jl = P(level l | match)          u_jl = P(level l | non-match)
    w_j  = log2(m_jl / u_jl)           W = Σ_j w_j   (match weight, bits; NOT a probability)
    posterior log-odds (bits) = log2(p / (1 - p)) + W
    posterior probability     = 1 / (1 + 2^-(posterior log-odds))

``p`` is the prior match probability **for the stated scope** (``all_pairs`` or
``candidate_population``). Conditional independence of fields is assumed; correlated fields
(for example city and postal code) inflate the evidence. Scores are evidence summaries from the
parameters supplied; they are calibrated only as far as those parameters were validated.

Missing values. ``missing="neutral"`` (default): a missing field contributes 0 and is excluded from
the parameter tables. ``missing="modeled"``: a ``missing`` level has its own m and u.
Insufficient evidence: fewer than ``min_compared_fields`` fields are present on both sides.

Artifacts. :meth:`FellegiSunterModel.to_dict` / :meth:`from_dict` are declarative JSON (no pickle,
no code). Custom functions and predicates are re-bound by name on load; the stored
``fingerprint`` is verified. Frequency counts are excluded unless explicitly requested.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from idem.comparison import (
    MISSING_LEVEL,
    Comparator,
    ComparisonFunction,
    ComparisonSpec,
    ComparisonVector,
    Exact,
)
from idem.contracts.linkage import Record, RecordKey
from idem.errors import ConfigurationError
from idem.matching.weighted import preprocess
from idem.probabilistic.frequency import TermFrequency

MODEL_VERSION = "fellegi-sunter/1"
SCHEMA = "idem.fellegi-sunter/1"
SCORE_TYPE = "fs_posterior_probability"
WEIGHT_TYPE = "fs_match_weight"
PriorScope = Literal["all_pairs", "candidate_population"]
MissingMode = Literal["neutral", "modeled"]
PRIOR_SCOPES: tuple[str, ...] = ("all_pairs", "candidate_population")
MISSING_MODES: tuple[str, ...] = ("neutral", "modeled")
MAX_ARTIFACT_BYTES = 2_000_000
_LN2 = math.log(2.0)
_SUM_TOL = 1e-9


def posterior_from_log2_odds(log2_odds: float) -> float:
    """Numerically stable 1 / (1 + 2^-x) for finite x (no overflow for large |x|)."""
    if not math.isfinite(log2_odds):
        raise ConfigurationError("log-odds must be finite")
    z = -log2_odds * _LN2
    if z >= 0:
        e = math.exp(-z)
        return e / (1.0 + e)
    return 1.0 / (1.0 + math.exp(z))


def _check_prior(value: object, owner: str = "prior") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigurationError(f"{owner} must be a finite probability")
    if not 0.0 < float(value) < 1.0:
        raise ConfigurationError(f"{owner} must satisfy 0 < p < 1")
    return float(value)


@dataclass(frozen=True, slots=True)
class FSContribution:
    """Per-field evidence. ``baseline_bits`` and ``tf_bits`` are reported separately."""

    field: str
    level: str
    m: float | None
    u: float | None
    baseline_bits: float
    tf_bits: float | None
    tf_status: str
    total_bits: float


@dataclass(frozen=True, slots=True)
class FSScore:
    """Scored pair. ``score`` is the posterior probability (``score_type``); ``match_weight`` is the
    summed log2 likelihood ratio and is never a probability."""

    left: RecordKey
    right: RecordKey
    status: Literal["SCORED", "INSUFFICIENT_EVIDENCE"]
    score: float | None
    match_weight: float | None
    prior_log2_odds: float
    posterior_log2_odds: float | None
    contributions: tuple[FSContribution, ...]
    prior_scope: str
    config_fingerprint: str
    comparator_fingerprint: str
    score_type: str = SCORE_TYPE
    model_version: str = MODEL_VERSION
    rules: tuple[str, ...] = ()

    def sort_key(self) -> tuple[float, RecordKey, RecordKey]:
        return (-(self.score if self.score is not None else -1.0), self.left, self.right)


class FellegiSunterModel:
    """Immutable Fellegi–Sunter parameters bound to a :class:`Comparator`."""

    __slots__ = (
        "_comparator",
        "_fingerprint",
        "_frequency",
        "_m",
        "_min_compared",
        "_missing",
        "_prior",
        "_prior_scope",
        "_training",
        "_u",
    )

    _comparator: Comparator
    _fingerprint: str
    _frequency: Mapping[str, TermFrequency]
    _m: tuple[Mapping[str, float], ...]
    _min_compared: int
    _missing: MissingMode
    _prior: float
    _prior_scope: PriorScope
    _training: Mapping[str, Any]
    _u: tuple[Mapping[str, float], ...]

    def __init__(
        self,
        comparator: Comparator,
        *,
        m: Mapping[str, Mapping[str, float]],
        u: Mapping[str, Mapping[str, float]],
        prior: float,
        prior_scope: PriorScope,
        missing: MissingMode = "neutral",
        min_compared_fields: int = 1,
        frequency: Mapping[str, TermFrequency] | None = None,
        training: Mapping[str, Any] | None = None,
    ) -> None:
        if not isinstance(comparator, Comparator):
            raise ConfigurationError("FellegiSunterModel needs a Comparator")
        if prior_scope not in PRIOR_SCOPES:
            raise ConfigurationError(f"prior_scope must be one of {list(PRIOR_SCOPES)}")
        if missing not in MISSING_MODES:
            raise ConfigurationError(f"missing must be one of {list(MISSING_MODES)}")
        if (
            isinstance(min_compared_fields, bool)
            or not isinstance(min_compared_fields, int)
            or not 1 <= min_compared_fields <= len(comparator.specs)
        ):
            raise ConfigurationError("min_compared_fields must be between 1 and the field count")
        _check_prior(prior)
        names = set(comparator.names)
        for label, table in (("m", m), ("u", u)):
            unknown = set(table) - names
            if unknown:
                raise ConfigurationError(f"{label} has parameters for unknown comparisons")
            missing_names = names - set(table)
            if missing_names:
                raise ConfigurationError(f"{label} is missing comparisons")
        frequency = dict(frequency or {})
        for name, tf in frequency.items():
            if name not in names:
                raise ConfigurationError("frequency table refers to an unknown comparison")
            spec = comparator.specs[comparator.names.index(name)]
            _check_frequency(spec, tf)

        m_tables: list[dict[str, float]] = []
        u_tables: list[dict[str, float]] = []
        for spec in comparator.specs:
            expected = set(spec.level_ids) | ({MISSING_LEVEL} if missing == "modeled" else set())
            m_tables.append(_validate_table(spec.name, "m", m[spec.name], expected))
            u_tables.append(_validate_table(spec.name, "u", u[spec.name], expected))

        object.__setattr__(self, "_comparator", comparator)
        object.__setattr__(self, "_m", tuple(MappingProxyType(t) for t in m_tables))
        object.__setattr__(self, "_u", tuple(MappingProxyType(t) for t in u_tables))
        object.__setattr__(self, "_prior", float(prior))
        object.__setattr__(self, "_prior_scope", prior_scope)
        object.__setattr__(self, "_missing", missing)
        object.__setattr__(self, "_min_compared", int(min_compared_fields))
        object.__setattr__(self, "_frequency", MappingProxyType(frequency))
        object.__setattr__(self, "_training", MappingProxyType(dict(training or {})))
        object.__setattr__(self, "_fingerprint", self._compute_fingerprint())

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("FellegiSunterModel is immutable; fit or construct a new model")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("FellegiSunterModel is immutable; fit or construct a new model")

    def __repr__(self) -> str:
        return (
            f"FellegiSunterModel(fingerprint={self._fingerprint!r}, "
            f"prior_scope={self._prior_scope!r}, fields={len(self._comparator.specs)})"
        )

    # -- read-only properties -----------------------------------------------------------------
    @property
    def comparator(self) -> Comparator:
        return self._comparator

    @property
    def prior(self) -> float:
        return self._prior

    @property
    def prior_scope(self) -> PriorScope:
        return self._prior_scope

    @property
    def missing(self) -> MissingMode:
        return self._missing

    @property
    def min_compared_fields(self) -> int:
        return self._min_compared

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    @property
    def training(self) -> Mapping[str, Any]:
        return self._training

    @property
    def frequency(self) -> Mapping[str, TermFrequency]:
        return self._frequency

    def m(self, name: str) -> Mapping[str, float]:
        return self._m[self._index(name)]

    def u(self, name: str) -> Mapping[str, float]:
        return self._u[self._index(name)]

    def _index(self, name: str) -> int:
        try:
            return self._comparator.names.index(name)
        except ValueError:
            raise KeyError(name) from None

    @property
    def warnings(self) -> tuple[str, ...]:
        """Structural diagnostics that do not invalidate the model (for example m <= u)."""
        out: list[str] = []
        for spec, m_table, u_table in zip(self._comparator.specs, self._m, self._u, strict=True):
            weak = [level for level in spec.level_ids if m_table[level] <= u_table[level]]
            if weak:
                out.append(
                    f"{spec.name}: {len(weak)} level(s) have m <= u (no or negative evidence)"
                )
            tf = self._frequency.get(spec.name)
            if tf is not None and tf.level in u_table:
                implied = tf.collision
                baseline = u_table[tf.level]
                if baseline > 2 * implied or baseline < implied / 2:
                    out.append(
                        f"{spec.name}: baseline u for {tf.level!r} ({baseline:.3g}) differs from "
                        f"the reference agreement probability ({implied:.3g}) by more than 2x; "
                        "check that the frequency reference matches the non-match population"
                    )
        return tuple(out)

    def with_frequency(self, frequency: Mapping[str, TermFrequency]) -> FellegiSunterModel:
        """A new model with the given term-frequency tables (new fingerprint)."""
        return FellegiSunterModel(
            self._comparator,
            m={spec.name: dict(self._m[i]) for i, spec in enumerate(self._comparator.specs)},
            u={spec.name: dict(self._u[i]) for i, spec in enumerate(self._comparator.specs)},
            prior=self._prior,
            prior_scope=self.prior_scope,
            missing=self.missing,
            min_compared_fields=self._min_compared,
            frequency=dict(frequency),
            training=self._training,
        )

    # -- fingerprint and serialization --------------------------------------------------------
    def _parameter_payload(self) -> list[dict[str, Any]]:
        out = []
        for i, spec in enumerate(self._comparator.specs):
            levels = sorted(self._m[i])
            out.append(
                {
                    "name": spec.name,
                    "m": {k: self._m[i][k] for k in levels},
                    "u": {k: self._u[i][k] for k in levels},
                }
            )
        return out

    def _compute_fingerprint(self) -> str:
        payload = {
            "schema": SCHEMA,
            "model_version": MODEL_VERSION,
            "comparator": self._comparator.fingerprint,
            "prior": self._prior,
            "prior_scope": self._prior_scope,
            "missing": self._missing,
            "min_compared_fields": self._min_compared,
            "parameters": self._parameter_payload(),
            "frequency": {k: tf.summary() for k, tf in sorted(self._frequency.items())},
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return "fs1-" + hashlib.sha256(blob).hexdigest()[:16]

    def to_dict(self, *, include_frequency_values: bool = False) -> dict[str, Any]:
        frequency: dict[str, Any] = {}
        for name, tf in sorted(self._frequency.items()):
            entry: dict[str, Any] = {**tf.summary(), "digest": tf.digest}
            if include_frequency_values:
                entry["counts"] = {k: tf.counts[k] for k in sorted(tf.counts)}
            frequency[name] = entry
        return {
            "schema": SCHEMA,
            "model_version": MODEL_VERSION,
            "comparator": self._comparator.describe(),
            "comparator_fingerprint": self._comparator.fingerprint,
            "prior": self._prior,
            "prior_scope": self._prior_scope,
            "missing": self._missing,
            "min_compared_fields": self._min_compared,
            "parameters": self._parameter_payload(),
            "frequency": frequency,
            "training": _json_safe(dict(self._training)),
            "fingerprint": self._fingerprint,
        }

    def to_json(self, *, include_frequency_values: bool = False) -> str:
        return json.dumps(
            self.to_dict(include_frequency_values=include_frequency_values),
            sort_keys=True,
            indent=2,
            ensure_ascii=True,
        )

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        functions: Mapping[str, ComparisonFunction] | None = None,
        predicates: Mapping[str, Callable[[str, str, float], bool]] | None = None,
        frequency: Mapping[str, TermFrequency] | None = None,
    ) -> FellegiSunterModel:
        """Rebuild and verify a model. Raises on schema, comparator or fingerprint mismatch."""
        if data.get("schema") != SCHEMA or data.get("model_version") != MODEL_VERSION:
            raise ConfigurationError("unsupported model schema or version")
        comparator = Comparator(
            [
                ComparisonSpec.from_description(item, functions=functions, predicates=predicates)
                for item in data["comparator"]
            ]
        )
        if comparator.fingerprint != data.get("comparator_fingerprint"):
            raise ConfigurationError("comparator fingerprint mismatch: artifact was modified")
        m: dict[str, dict[str, float]] = {}
        u: dict[str, dict[str, float]] = {}
        for item in data["parameters"]:
            m[str(item["name"])] = {str(k): float(v) for k, v in item["m"].items()}
            u[str(item["name"])] = {str(k): float(v) for k, v in item["u"].items()}
        tables = dict(frequency or {})
        for name, entry in (data.get("frequency") or {}).items():
            if name in tables:
                continue
            if "counts" not in entry:
                raise ConfigurationError(
                    f"frequency table for {name!r} must be supplied by the caller (not exported)"
                )
            tables[name] = TermFrequency(
                level=str(entry["level"]),
                preprocess=entry["preprocess"],
                smoothing=float(entry["smoothing"]),
                unseen=entry["unseen"],
                total=int(entry["total"]),
                counts={str(k): int(v) for k, v in entry["counts"].items()},
            )
        for name, entry in (data.get("frequency") or {}).items():
            supplied = tables.get(name)
            if supplied is None:
                raise ConfigurationError(f"frequency table for {name!r} is required")
            if supplied.digest != entry.get("digest"):
                raise ConfigurationError(f"frequency table for {name!r} does not match the model")
        model = cls(
            comparator,
            m=m,
            u=u,
            prior=float(data["prior"]),
            prior_scope=data["prior_scope"],
            missing=data["missing"],
            min_compared_fields=int(data["min_compared_fields"]),
            frequency=tables,
            training=data.get("training") or {},
        )
        if model.fingerprint != data.get("fingerprint"):
            raise ConfigurationError("model fingerprint mismatch: artifact was modified")
        return model

    @classmethod
    def from_json(
        cls,
        text: str,
        *,
        functions: Mapping[str, ComparisonFunction] | None = None,
        predicates: Mapping[str, Callable[[str, str, float], bool]] | None = None,
        frequency: Mapping[str, TermFrequency] | None = None,
    ) -> FellegiSunterModel:
        if len(text.encode("utf-8")) > MAX_ARTIFACT_BYTES:
            raise ConfigurationError("model artifact is larger than the 2 MB limit")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise ConfigurationError("model artifact is not valid JSON") from None
        if not isinstance(data, dict):
            raise ConfigurationError("model artifact must be a JSON object")
        return cls.from_dict(data, functions=functions, predicates=predicates, frequency=frequency)

    # -- scoring ------------------------------------------------------------------------------
    def score(
        self,
        vector: ComparisonVector,
        records: tuple[Record, Record] | None = None,
        *,
        rules: tuple[str, ...] = (),
    ) -> FSScore:
        """Score one vector. ``records`` (left, right) is required only when a frequency table
        applies to a level of the vector."""
        if vector.comparator != self._comparator.fingerprint:
            raise ConfigurationError("vector was produced by a different comparator")
        specs = self._comparator.specs
        if len(vector.levels) != len(specs):
            raise ConfigurationError("vector length does not match the comparator")
        contributions: list[FSContribution] = []
        total = 0.0
        compared = 0
        for i, spec in enumerate(specs):
            level = vector.levels[i]
            if level == MISSING_LEVEL:
                if self._missing == "modeled":
                    m = self._m[i][MISSING_LEVEL]
                    u = self._u[i][MISSING_LEVEL]
                    bits = math.log(m / u) / _LN2
                    contributions.append(
                        FSContribution(spec.name, level, m, u, bits, None, "missing", bits)
                    )
                    total += bits
                else:
                    contributions.append(
                        FSContribution(spec.name, level, None, None, 0.0, None, "missing", 0.0)
                    )
                continue
            m = self._m[i][level]
            u = self._u[i][level]
            baseline = math.log(m / u) / _LN2
            compared += 1
            tf_bits: float | None = None
            tf_status = "not_applicable"
            tf = self._frequency.get(spec.name)
            if tf is not None and level == tf.level:
                if records is None:
                    raise ConfigurationError(
                        f"{spec.name}: frequency adjustment needs the record pair"
                    )
                value = preprocess(records[0].get(spec.field or spec.name) or "", tf.preprocess)
                tf_bits, tf_status = tf.adjustment_bits(value)
            bits = baseline + (tf_bits or 0.0)
            total += bits
            contributions.append(
                FSContribution(spec.name, level, m, u, baseline, tf_bits, tf_status, bits)
            )
        left, right = vector.left, vector.right
        prior_bits = math.log(self._prior / (1.0 - self._prior)) / _LN2
        if compared < self._min_compared:
            return FSScore(
                left,
                right,
                "INSUFFICIENT_EVIDENCE",
                None,
                None,
                prior_bits,
                None,
                tuple(contributions),
                self._prior_scope,
                self._fingerprint,
                self._comparator.fingerprint,
                rules=rules,
            )
        posterior_bits = prior_bits + total
        return FSScore(
            left,
            right,
            "SCORED",
            posterior_from_log2_odds(posterior_bits),
            total,
            prior_bits,
            posterior_bits,
            tuple(contributions),
            self._prior_scope,
            self._fingerprint,
            self._comparator.fingerprint,
            rules=rules,
        )

    def iter_score(
        self,
        vectors: Iterable[ComparisonVector],
        records: Mapping[RecordKey, Record] | None = None,
    ) -> Iterator[FSScore]:
        """Lazy scoring in input order. ``records`` is needed only for frequency adjustments."""
        for vector in vectors:
            pair: tuple[Record, Record] | None = None
            if records is not None:
                pair = (records[vector.left], records[vector.right])
            yield self.score(vector, pair)

    def score_many(
        self,
        vectors: Iterable[ComparisonVector],
        records: Mapping[RecordKey, Record] | None = None,
    ) -> list[FSScore]:
        """Scored pairs sorted by posterior probability (desc), then keys (materialized)."""
        out = list(self.iter_score(vectors, records))
        out.sort(key=FSScore.sort_key)
        return out


def _check_frequency(spec: ComparisonSpec, tf: TermFrequency) -> None:
    levels = {level.id: level for level in spec.levels}
    level = levels.get(tf.level)
    if level is None:
        raise ConfigurationError(f"{spec.name}: frequency level is not a comparison level")
    if not isinstance(level.predicate, Exact):
        raise ConfigurationError(
            f"{spec.name}: frequency adjustment applies to an exact level only"
        )
    if tf.preprocess != spec.preprocess:
        raise ConfigurationError(
            f"{spec.name}: frequency preprocessing differs from the comparison"
        )


def _validate_table(
    name: str, label: str, table: Mapping[str, float], expected: set[str]
) -> dict[str, float]:
    if set(table) != expected:
        raise ConfigurationError(f"{name}: {label} must have exactly the levels {sorted(expected)}")
    out: dict[str, float] = {}
    for level, value in table.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ConfigurationError(f"{name}: {label} probabilities must be finite numbers")
        if not 0.0 < float(value) < 1.0:
            raise ConfigurationError(f"{name}: {label} probabilities must satisfy 0 < p < 1")
        out[level] = float(value)
    total = sum(out.values())
    if abs(total - 1.0) > _SUM_TOL:
        raise ConfigurationError(f"{name}: {label} probabilities must sum to 1 (got {total:.12g})")
    return out


def _json_safe(value: object) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _json_safe(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple, frozenset, set)):
        items = [_json_safe(v) for v in value]
        return sorted(items, key=str) if isinstance(value, (frozenset, set)) else items
    if isinstance(value, bool) or value is None or isinstance(value, (int, float, str)):
        return value
    raise ConfigurationError("training provenance must contain only JSON-safe values")


def check_population(model: FellegiSunterModel, population: str) -> tuple[str, ...]:
    """Warnings when scoring a population other than the one the model was fitted on."""
    fitted = model.training.get("population")
    if fitted is None or fitted == population:
        return ()
    if model.prior_scope == "candidate_population":
        return (
            "scoring a different candidate population than the one the model was fitted on; "
            "the candidate-conditioned prior does not transfer automatically",
        )
    return ("scoring a different population than the one the model was fitted on",)


def population_fingerprint(keys: Iterable[tuple[RecordKey, RecordKey]]) -> str:
    """Order-independent fingerprint of a set of pairs (hash only; no values or keys stored)."""
    digest = hashlib.sha256()
    for item in sorted(sorted((str(a), str(b))) for a, b in keys):
        digest.update(json.dumps(item, separators=(",", ":")).encode("utf-8"))
        digest.update(b"\n")
    return "pop1-" + digest.hexdigest()[:16]
