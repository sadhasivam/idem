"""Algorithm registry: discovery, metadata and configured instances.

from idem import algorithms
algorithms.list(category="similarity")
algorithms.describe("jaro_winkler")
comparator = algorithms.create("jaro_winkler", prefix_weight=0.1)
comparator("ACME CORP", "ACME CORPORATION")
"""

from __future__ import annotations

import builtins
from typing import Any

from idem.algorithms.catalog import SPECS
from idem.algorithms.registry import (
    AlgorithmRegistry,
    AlgorithmSpec,
    ConfiguredAlgorithm,
    Parameter,
)

REGISTRY = AlgorithmRegistry(SPECS)


def list(category: str | None = None, family: str | None = None) -> builtins.list[AlgorithmSpec]:
    return REGISTRY.list(category, family)


def describe(algorithm_id: str) -> AlgorithmSpec:
    return REGISTRY.describe(algorithm_id)


def create(algorithm_id: str, **params: Any) -> ConfiguredAlgorithm:
    return REGISTRY.create(algorithm_id, **params)


__all__ = [
    "REGISTRY",
    "AlgorithmRegistry",
    "AlgorithmSpec",
    "ConfiguredAlgorithm",
    "Parameter",
    "create",
    "describe",
    "list",
]
