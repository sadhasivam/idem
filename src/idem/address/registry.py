"""Immutable provider registry keyed by ISO 3166-1 alpha-2 country code.

There is no global registry: each :class:`~idem.address.processor.AddressProcessor`
holds its own. Use :meth:`ProviderRegistry.with_provider` to replace or add a
provider (for example an in-house or locally installed commercial engine).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from types import MappingProxyType

from idem.address.protocols import AddressProvider
from idem.errors import ConfigurationError

COUNTRY_CODE_RE = re.compile(r"[A-Z]{2}", re.ASCII)


class ProviderRegistry:
    __slots__ = ("_providers",)

    def __init__(self, providers: Iterable[AddressProvider] = ()) -> None:
        table: dict[str, AddressProvider] = {}
        for provider in providers:
            code = provider.country_code
            if not isinstance(code, str) or not COUNTRY_CODE_RE.fullmatch(code):
                raise ConfigurationError(
                    "provider.country_code must be an upper-case ISO alpha-2 code"
                )
            if code in table:
                raise ConfigurationError(f"duplicate provider for country {code}")
            table[code] = provider
        self._providers: Mapping[str, AddressProvider] = MappingProxyType(table)

    @classmethod
    def default(cls) -> ProviderRegistry:
        """A new registry containing only the built-in US provider."""
        from idem.address.providers.us import UnitedStatesProvider

        return cls([UnitedStatesProvider()])

    def get(self, country_code: str) -> AddressProvider | None:
        return self._providers.get(country_code)

    def with_provider(self, provider: AddressProvider) -> ProviderRegistry:
        """Return a new registry with ``provider`` added or replacing the existing one."""
        others = [p for code, p in self._providers.items() if code != provider.country_code]
        return ProviderRegistry([*others, provider])

    def without(self, country_code: str) -> ProviderRegistry:
        return ProviderRegistry(p for code, p in self._providers.items() if code != country_code)

    @property
    def countries(self) -> tuple[str, ...]:
        return tuple(sorted(self._providers))

    def __repr__(self) -> str:
        return f"ProviderRegistry(countries={self.countries!r})"
