"""Immutable algorithm metadata and an explicit registry.

No dynamic imports, no plugin discovery: every entry is registered in
:mod:`idem.algorithms.catalog` by direct reference to an implemented function.
Planned algorithms are never registered.
"""

from __future__ import annotations

import builtins
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal

from idem.errors import ConfigurationError

Category = Literal["similarity", "distance", "phonetic", "text"]
Direction = Literal["higher_is_more_similar", "lower_is_more_similar", "not_applicable"]
ParamType = Literal["int", "float", "bool", "str", "enum"]


@dataclass(frozen=True, slots=True)
class Parameter:
    name: str
    type: ParamType
    default: Any
    description: str
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[Any, ...] = ()

    def validate(self, value: Any) -> Any:
        if self.type == "bool":
            if not isinstance(value, bool):
                raise ConfigurationError(f"parameter {self.name} must be bool")
            return value
        if self.type == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ConfigurationError(f"parameter {self.name} must be int")
        elif self.type == "float":
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ConfigurationError(f"parameter {self.name} must be a finite number")
            value = float(value)
        elif self.type == "enum":
            if value not in self.choices:
                raise ConfigurationError(
                    f"parameter {self.name} must be one of {list(self.choices)}"
                )
            return value
        elif self.type == "str" and not isinstance(value, str):
            raise ConfigurationError(f"parameter {self.name} must be str")
        if self.minimum is not None and value < self.minimum:
            raise ConfigurationError(f"parameter {self.name} must be >= {self.minimum}")
        if self.maximum is not None and value > self.maximum:
            raise ConfigurationError(f"parameter {self.name} must be <= {self.maximum}")
        return value


@dataclass(frozen=True, slots=True)
class AlgorithmSpec:
    """Registry metadata. ``function`` is the implemented callable."""

    id: str
    name: str
    version: str
    category: Category
    family: str
    function: Callable[..., Any] | None = field(default=None, repr=False, compare=False)
    input_type: str = "str, str"
    output_type: str = "float"
    units: str = "similarity ratio"
    score_range: tuple[float, float] | None = (0.0, 1.0)
    direction: Direction = "higher_is_more_similar"
    symmetric: bool = True
    deterministic: bool = True
    languages: tuple[str, ...] = ("any",)
    unicode: str = "code points"
    parameters: tuple[Parameter, ...] = ()
    missing: str = "None is rejected (InputTypeError); callers decide missing-value policy"
    empty: str = "both empty -> 1.0; one empty -> 0.0"
    complexity: str = ""
    backend: str = "python"
    dependencies: tuple[str, ...] = ()
    security_suitable: bool = False
    references: tuple[str, ...] = ()
    notes: str = ""
    #: True when the algorithm needs a fitted model (e.g. TF-IDF). Such entries are listed
    #: for discovery but cannot be created from the registry; use the fitted model's API.
    fitted: bool = False

    @property
    def short_id(self) -> str:
        return self.id.split(".", 1)[1]

    @property
    def is_pairwise_similarity(self) -> bool:
        return (
            not self.fitted
            and self.category == "similarity"
            and self.score_range == (0.0, 1.0)
            and self.input_type == "str, str"
        )

    def defaults(self) -> dict[str, Any]:
        return {p.name: p.default for p in self.parameters}


class ConfiguredAlgorithm:
    """A registry entry bound to validated parameters. Callable."""

    __slots__ = ("_params", "_spec")
    _params: Mapping[str, Any]
    _spec: AlgorithmSpec

    def __init__(self, spec: AlgorithmSpec, params: Mapping[str, Any]) -> None:
        object.__setattr__(self, "_spec", spec)
        object.__setattr__(self, "_params", MappingProxyType(dict(params)))

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("ConfiguredAlgorithm is immutable; create a new one")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("ConfiguredAlgorithm is immutable; create a new one")

    @property
    def spec(self) -> AlgorithmSpec:
        return self._spec

    @property
    def params(self) -> Mapping[str, Any]:
        return self._params

    def __call__(self, *args: Any) -> Any:
        function = self._spec.function
        if function is None:
            raise ConfigurationError(f"{self._spec.id} is metadata only; it has no executable")
        return function(*args, **self._params)

    def __repr__(self) -> str:
        return f"ConfiguredAlgorithm({self.spec.id!r}, params={dict(self.params)!r})"


class AlgorithmRegistry:
    __slots__ = ("_by_id",)

    def __init__(self, specs: Iterable[AlgorithmSpec]) -> None:
        table: dict[str, AlgorithmSpec] = {}
        for spec in specs:
            if spec.id in table:
                raise ConfigurationError(f"duplicate algorithm id {spec.id}")
            table[spec.id] = spec
        self._by_id: Mapping[str, AlgorithmSpec] = MappingProxyType(table)

    def list(
        self, category: str | None = None, family: str | None = None
    ) -> builtins.list[AlgorithmSpec]:
        return [
            s
            for s in self._by_id.values()
            if (category is None or s.category == category)
            and (family is None or s.family == family)
        ]

    def describe(self, algorithm_id: str) -> AlgorithmSpec:
        """Look up by qualified id (``similarity.jaro_winkler``) or unique short id
        (``jaro_winkler``)."""
        if algorithm_id in self._by_id:
            return self._by_id[algorithm_id]
        matches = [s for s in self._by_id.values() if s.short_id == algorithm_id]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise KeyError(f"unknown algorithm {algorithm_id!r}")
        raise KeyError(
            f"ambiguous algorithm id {algorithm_id!r}: use one of {sorted(s.id for s in matches)}"
        )

    def create(self, algorithm_id: str, **params: Any) -> ConfiguredAlgorithm:
        spec = self.describe(algorithm_id)
        if spec.fitted:
            raise ConfigurationError(
                f"{spec.id} needs a fitted model; create and fit it through its own API"
            )
        known = {p.name: p for p in spec.parameters}
        unknown = sorted(set(params) - set(known))
        if unknown:
            raise ConfigurationError(f"{spec.id} has no parameters {unknown}")
        values = spec.defaults()
        for name, value in params.items():
            values[name] = known[name].validate(value)
        return ConfiguredAlgorithm(spec, values)

    def ids(self) -> tuple[str, ...]:
        return tuple(self._by_id)
