"""Comparison specifications: ordered, mutually exclusive levels per field pair (0.4).

For a field pair that is present on both sides, the **first** level whose predicate holds wins.
The last level has predicate ``None`` (exhaustive fallback). A missing value on either side maps
to the reserved level :data:`MISSING_LEVEL`; it is never a disagreement.

Predicates are declarative:

* :class:`Exact` - preprocessed values are equal (the algorithm is not evaluated);
* :class:`AtLeast` - similarity >= threshold (similarity algorithms only);
* :class:`Between` - ``lower <= value < upper`` for a numeric algorithm output (e.g. a distance);
* :class:`Custom` - a named caller function ``(left, right, value) -> bool``.

Similarity thresholds must strictly decrease along the level order, so a later level cannot be
unreachable behind an earlier one. Levels are categorical evidence: the similarity behind a level
is optional evidence, never a probability.
"""

from __future__ import annotations

import dataclasses
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal, Protocol

from idem.algorithms import REGISTRY, ConfiguredAlgorithm
from idem.errors import ConfigurationError
from idem.matching.weighted import Preprocess, preprocess

MISSING_LEVEL = "missing"
SPEC_SCHEMA = "comparison/1"
_LEVEL_ID = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_PREPROCESS: tuple[str, ...] = ("none", "casefold", "casefold_fold_diacritics")
_TOL = 1e-12


def _finite(owner: str, name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigurationError(f"{owner}.{name} must be a finite number")
    return float(value)


@dataclass(frozen=True, slots=True)
class Exact:
    """Preprocessed values are equal."""

    kind: Literal["exact"] = "exact"


@dataclass(frozen=True, slots=True)
class AtLeast:
    """Similarity >= ``threshold`` (0 < threshold <= 1; similarity algorithms only)."""

    threshold: float
    kind: Literal["at_least"] = "at_least"

    def __post_init__(self) -> None:
        value = _finite("AtLeast", "threshold", self.threshold)
        if not 0.0 < value <= 1.0:
            raise ConfigurationError("AtLeast.threshold must be in (0, 1]")
        object.__setattr__(self, "threshold", value)


@dataclass(frozen=True, slots=True)
class Between:
    """``lower <= value < upper`` for a numeric algorithm output (``upper=None``: unbounded)."""

    lower: float
    upper: float | None = None
    kind: Literal["between"] = "between"

    def __post_init__(self) -> None:
        lower = _finite("Between", "lower", self.lower)
        if lower < 0:
            raise ConfigurationError("Between.lower must be >= 0")
        upper = None if self.upper is None else _finite("Between", "upper", self.upper)
        if upper is not None and upper <= lower:
            raise ConfigurationError("Between.upper must be greater than lower")
        if lower == 0 and upper is None:
            raise ConfigurationError(
                "Between(0, None) always holds; use the fallback level instead"
            )
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)


@dataclass(frozen=True, slots=True)
class Custom:
    """Named caller predicate ``(left, right, value) -> bool`` on preprocessed values.

    Only ``name`` is serialized. Loading a model that uses a custom predicate requires the
    caller to supply the function under the same name.
    """

    name: str
    function: Callable[[str, str, float], bool] = dataclasses.field(repr=False, compare=False)
    kind: Literal["custom"] = "custom"

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME.match(self.name):
            raise ConfigurationError("Custom predicate name must match [a-z][a-z0-9_]*")
        if not callable(self.function):
            raise ConfigurationError("Custom predicate function must be callable")


Predicate = Exact | AtLeast | Between | Custom


@dataclass(frozen=True, slots=True)
class Level:
    """One ordered level. ``predicate=None`` marks the exhaustive fallback (must be last)."""

    id: str
    predicate: Predicate | None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _LEVEL_ID.match(self.id):
            raise ConfigurationError("level id must match [a-z][a-z0-9_]* (max 32 characters)")
        if self.id == MISSING_LEVEL:
            raise ConfigurationError(f"{MISSING_LEVEL!r} is reserved for missing values")


class ComparisonFunction(Protocol):
    """Caller-supplied string comparison. Only ``function_id`` and ``function_version`` are
    serialized and fingerprinted; ``__call__`` must be deterministic and return a number."""

    @property
    def function_id(self) -> str: ...

    @property
    def function_version(self) -> str: ...

    def __call__(self, left: str, right: str) -> float: ...


@dataclass(frozen=True, slots=True)
class CustomFunction:
    """A plain callable wrapped with a stable id and version (satisfies ComparisonFunction).

    ``output="similarity"`` (default): the result must lie in [0, 1] and supports :class:`AtLeast`.
    ``output="numeric"``: any finite number; supports :class:`Between` only.
    """

    function_id: str
    function_version: str
    function: Callable[[str, str], float] = dataclasses.field(repr=False, compare=False)
    output: Literal["similarity", "numeric"] = "similarity"

    def __post_init__(self) -> None:
        if not isinstance(self.function_id, str) or not _NAME.match(self.function_id):
            raise ConfigurationError("function_id must match [a-z][a-z0-9_]*")
        if not isinstance(self.function_version, str) or not self.function_version:
            raise ConfigurationError("function_version must be a non-empty str")
        if not callable(self.function):
            raise ConfigurationError("function must be callable")
        if self.output not in ("similarity", "numeric"):
            raise ConfigurationError("output must be 'similarity' or 'numeric'")

    def __call__(self, left: str, right: str) -> float:
        return self.function(left, right)


@dataclass(frozen=True, slots=True)
class _Bound:
    function_id: str
    function_version: str
    kind: Literal["similarity", "distance", "numeric"]
    call: Callable[[str, str], Any] = dataclasses.field(repr=False)
    params: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    source: Literal["registry", "custom"] = "registry"


def _predicate_description(predicate: Predicate | None) -> dict[str, Any]:
    if predicate is None:
        return {"kind": "fallback"}
    if isinstance(predicate, Exact):
        return {"kind": "exact"}
    if isinstance(predicate, AtLeast):
        return {"kind": "at_least", "threshold": predicate.threshold}
    if isinstance(predicate, Between):
        return {"kind": "between", "lower": predicate.lower, "upper": predicate.upper}
    return {"kind": "custom", "name": predicate.name}


@dataclass(frozen=True, slots=True)
class ComparisonSpec:
    """One comparison of ``field`` (left) against ``right_field`` (right) with ordered levels.

    ``algorithm`` is a registry id (``"similarity.jaro_winkler"``, with ``params``) or a
    :class:`ComparisonFunction`. Registry similarities support :class:`AtLeast`; numeric outputs
    (distances, custom functions) support :class:`Between`.
    """

    name: str
    levels: tuple[Level, ...]
    algorithm: str | ComparisonFunction
    params: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    field: str | None = None
    right_field: str | None = None
    preprocess: Preprocess = "casefold"
    _bound: _Bound | None = dataclasses.field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME.match(self.name):
            raise ConfigurationError("ComparisonSpec.name must match [a-z][a-z0-9_]* (max 64)")
        if self.preprocess not in _PREPROCESS:
            raise ConfigurationError("ComparisonSpec.preprocess is not a supported mode")
        left = self.field or self.name
        right = self.right_field or left
        for label, value in (("field", left), ("right_field", right)):
            if not isinstance(value, str) or not value:
                raise ConfigurationError(f"ComparisonSpec.{label} must be a non-empty str")
        object.__setattr__(self, "field", left)
        object.__setattr__(self, "right_field", right)
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))
        object.__setattr__(self, "levels", tuple(self.levels))
        object.__setattr__(self, "_bound", self._bind())
        self._check_levels()

    def _bind(self) -> _Bound:
        algo = self.algorithm
        if isinstance(algo, str):
            try:
                configured: ConfiguredAlgorithm = REGISTRY.create(algo, **dict(self.params))
            except KeyError as exc:
                raise ConfigurationError(str(exc)) from None
            spec = configured.spec
            if spec.fitted:
                raise ConfigurationError(
                    f"{spec.id} needs a fitted model; pass a ComparisonFunction instead"
                )
            if spec.input_type != "str, str":
                raise ConfigurationError(f"{spec.id} does not compare two strings")
            if spec.is_pairwise_similarity:
                kind: Literal["similarity", "distance", "numeric"] = "similarity"
            elif spec.category == "distance":
                kind = "distance"
            else:
                raise ConfigurationError(f"{spec.id} is not a similarity or distance")
            return _Bound(spec.id, spec.version, kind, configured, dict(configured.params))
        if not callable(algo):
            raise ConfigurationError("algorithm must be a registry id or a ComparisonFunction")
        function_id = getattr(algo, "function_id", None)
        function_version = getattr(algo, "function_version", None)
        if not isinstance(function_id, str) or not _NAME.match(function_id):
            raise ConfigurationError(
                "custom algorithm needs a function_id matching [a-z][a-z0-9_]*"
            )
        if not isinstance(function_version, str) or not function_version:
            raise ConfigurationError("custom algorithm needs a non-empty function_version")
        if self.params:
            raise ConfigurationError("params apply only to registry algorithms")
        output = getattr(algo, "output", "similarity")
        if output == "similarity":
            return _Bound(function_id, function_version, "similarity", algo, {}, "custom")
        if output == "numeric":
            return _Bound(function_id, function_version, "numeric", algo, {}, "custom")
        raise ConfigurationError("custom output must be 'similarity' or 'numeric'")

    def _check_levels(self) -> None:
        if len(self.levels) < 2:
            raise ConfigurationError(f"{self.name}: at least two levels are required")
        ids = [level.id for level in self.levels]
        if len(set(ids)) != len(ids):
            raise ConfigurationError(f"{self.name}: level ids must be unique")
        if self.levels[-1].predicate is not None:
            raise ConfigurationError(f"{self.name}: the last level must be the fallback")
        if any(level.predicate is None for level in self.levels[:-1]):
            raise ConfigurationError(f"{self.name}: only the last level may be the fallback")
        bound = self._require_bound()
        previous: float | None = None
        for level in self.levels:
            predicate = level.predicate
            if isinstance(predicate, AtLeast):
                if bound.kind != "similarity":
                    raise ConfigurationError(
                        f"{self.name}: AtLeast needs a similarity algorithm in [0, 1]"
                    )
                if previous is not None and predicate.threshold >= previous:
                    raise ConfigurationError(
                        f"{self.name}: AtLeast thresholds must strictly decrease by level order"
                    )
                previous = predicate.threshold
            elif (
                isinstance(predicate, Between)
                and bound.kind == "similarity"
                and predicate.lower > 1.0
            ):
                raise ConfigurationError(f"{self.name}: Between range is outside [0, 1]")

    @property
    def algorithm_id(self) -> str:
        return self._require_bound().function_id

    @property
    def algorithm_version(self) -> str:
        return self._require_bound().function_version

    @property
    def level_ids(self) -> tuple[str, ...]:
        """Non-missing level ids in evaluation order (the fallback is last)."""
        return tuple(level.id for level in self.levels)

    @property
    def is_similarity(self) -> bool:
        return self._require_bound().kind == "similarity"

    def _require_bound(self) -> _Bound:
        bound = self._bound
        if bound is None:  # pragma: no cover - set in __post_init__
            raise ConfigurationError("comparison is not bound")
        return bound

    def value(self, left: str, right: str) -> float:
        """Algorithm output for preprocessed values, with the output contract checked."""
        raw = self._require_bound().call(left, right)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
            raise ConfigurationError(
                f"{self.name}: algorithm returned a non-numeric or non-finite value"
            )
        if self.is_similarity and not -_TOL <= raw <= 1.0 + _TOL:
            raise ConfigurationError(
                f"{self.name}: similarity algorithm returned a value outside [0, 1]"
            )
        return float(raw)

    def level_of(self, left: str, right: str) -> tuple[str, float | None]:
        """Level id for two present (non-empty) values, and the value if it was computed."""
        a = preprocess(left, self.preprocess)
        b = preprocess(right, self.preprocess)
        value: float | None = None
        for level in self.levels:
            predicate = level.predicate
            if predicate is None:
                return level.id, value
            if isinstance(predicate, Exact):
                holds = a == b
            else:
                if value is None:
                    value = self.value(a, b)
                if isinstance(predicate, AtLeast):
                    holds = value >= predicate.threshold
                elif isinstance(predicate, Between):
                    holds = value >= predicate.lower and (
                        predicate.upper is None or value < predicate.upper
                    )
                else:
                    holds = bool(predicate.function(a, b, value))
            if holds:
                return level.id, value
        raise ConfigurationError(f"{self.name}: no level matched")  # pragma: no cover

    def describe(self) -> dict[str, Any]:
        """Declarative description (JSON-safe). Used for the fingerprint and model artifacts."""
        bound = self._require_bound()
        if bound.source == "registry":
            algorithm: dict[str, Any] = {
                "kind": "registry",
                "id": bound.function_id,
                "version": bound.function_version,
                "params": {k: bound.params[k] for k in sorted(bound.params)},
            }
        else:
            algorithm = {
                "kind": "custom",
                "id": bound.function_id,
                "version": bound.function_version,
                "output": bound.kind,
            }
        return {
            "name": self.name,
            "field": self.field,
            "right_field": self.right_field,
            "preprocess": self.preprocess,
            "algorithm": algorithm,
            "levels": [
                {"id": level.id, "predicate": _predicate_description(level.predicate)}
                for level in self.levels
            ],
        }

    @staticmethod
    def from_description(
        data: Mapping[str, Any],
        *,
        functions: Mapping[str, ComparisonFunction] | None = None,
        predicates: Mapping[str, Callable[[str, str, float], bool]] | None = None,
    ) -> ComparisonSpec:
        """Rebuild a spec from :meth:`describe` output. Custom functions and predicates are
        looked up by name in the caller's mappings; nothing is imported."""
        algo = data.get("algorithm")
        if not isinstance(algo, Mapping):
            raise ConfigurationError("comparison description has no algorithm")
        algorithm: str | ComparisonFunction
        params: Mapping[str, Any] = {}
        if algo.get("kind") == "registry":
            algorithm = str(algo.get("id", ""))
            params = dict(algo.get("params") or {})
        elif algo.get("kind") == "custom":
            name = str(algo.get("id", ""))
            if functions is None or name not in functions:
                raise ConfigurationError(f"custom comparison function {name!r} must be supplied")
            algorithm = functions[name]
            if getattr(algorithm, "function_version", None) != algo.get("version"):
                raise ConfigurationError(f"custom function {name!r} version does not match")
            if getattr(algorithm, "output", "similarity") != algo.get("output", "similarity"):
                raise ConfigurationError(f"custom function {name!r} output kind does not match")
        else:
            raise ConfigurationError("unknown algorithm kind")
        levels: list[Level] = []
        for item in data.get("levels", []):
            levels.append(Level(str(item["id"]), _predicate_from(item["predicate"], predicates)))
        return ComparisonSpec(
            name=str(data["name"]),
            levels=tuple(levels),
            algorithm=algorithm,
            params=params,
            field=str(data["field"]),
            right_field=str(data["right_field"]),
            preprocess=data.get("preprocess", "casefold"),
        )


def _predicate_from(
    item: Mapping[str, Any],
    predicates: Mapping[str, Callable[[str, str, float], bool]] | None,
) -> Predicate | None:
    kind = item.get("kind")
    if kind == "fallback":
        return None
    if kind == "exact":
        return Exact()
    if kind == "at_least":
        return AtLeast(float(item["threshold"]))
    if kind == "between":
        upper = item.get("upper")
        return Between(float(item["lower"]), None if upper is None else float(upper))
    if kind == "custom":
        name = str(item.get("name", ""))
        if predicates is None or name not in predicates:
            raise ConfigurationError(f"custom predicate {name!r} must be supplied")
        return Custom(name, predicates[name])
    raise ConfigurationError("unknown predicate kind")


def describe_all(specs: Sequence[ComparisonSpec]) -> list[dict[str, Any]]:
    return [spec.describe() for spec in specs]
