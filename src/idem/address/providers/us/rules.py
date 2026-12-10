"""Loader for the bundled, versioned US rule tables (USPS Publication 28 derived).

Tables are read once per process from package data via ``importlib.resources``
and exposed as immutable mappings. No network access, no runtime downloads.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True, slots=True)
class UsRules:
    rules_id: str
    rules_version: str
    #: Any published suffix spelling -> USPS standard abbreviation.
    suffixes: Mapping[str, str]
    #: Directional word or abbreviation -> abbreviation.
    directionals: Mapping[str, str]
    #: Unit designator word or abbreviation -> abbreviation.
    units: Mapping[str, str]
    units_requiring_identifier: frozenset[str]
    #: State/possession code or name -> (code, category).
    states: Mapping[str, tuple[str, str]]


def _load(name: str) -> Any:
    resource = files("idem.address.providers.us").joinpath("rules", name)
    return json.loads(resource.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_rules() -> UsRules:
    manifest = _load("manifest.json")
    suffixes: dict[str, str] = {}
    for entry in _load("street_suffixes.json")["entries"]:
        for variant in entry["variants"]:
            existing = suffixes.get(variant)
            if existing is not None and existing != entry["standard"]:
                raise RuntimeError(f"conflicting suffix rule for {variant}")
            suffixes[variant] = entry["standard"]
    directionals: dict[str, str] = {}
    for entry in _load("directionals.json")["entries"]:
        directionals[entry["name"]] = entry["abbreviation"]
        directionals[entry["abbreviation"]] = entry["abbreviation"]
    units: dict[str, str] = {}
    requiring: set[str] = set()
    for entry in _load("unit_designators.json")["entries"]:
        units[entry["name"]] = entry["abbreviation"]
        units[entry["abbreviation"]] = entry["abbreviation"]
        if entry["requires_identifier"]:
            requiring.add(entry["abbreviation"])
    states: dict[str, tuple[str, str]] = {}
    for entry in _load("states.json")["entries"]:
        value = (entry["code"], entry["category"])
        states[entry["code"]] = value
        states[entry["name"]] = value
    return UsRules(
        rules_id=manifest["rules_id"],
        rules_version=manifest["rules_version"],
        suffixes=MappingProxyType(suffixes),
        directionals=MappingProxyType(directionals),
        units=MappingProxyType(units),
        units_requiring_identifier=frozenset(requiring),
        states=MappingProxyType(states),
    )
