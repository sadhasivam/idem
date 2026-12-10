# ADR-0003: Explicit country, immutable provider registry

* Status: Accepted (2026-12-10)

## Decision
* `country_code` must be an ISO alpha-2 code supplied by the caller. A default is used only
  when the caller explicitly sets `AddressProcessor(default_country_code=...)` or
  `AttributeMapping(country_code_default=...)`, and its use is reported
  (`ADDR.COUNTRY.DEFAULT_APPLIED`).
* Missing country → FAILED. Unknown or unregistered country → UNSUPPORTED_COUNTRY, and no US
  rules are applied. Lower-case ASCII input (`us`) is upper-cased. Alpha-3 (`USA`) is rejected.
* `ProviderRegistry` is an immutable value object. `ProviderRegistry.default()` builds a new
  registry containing the US provider. Providers are `typing.Protocol` implementations; there
  is no plugin discovery.
* Puerto Rico, military (AA/AE/AP) and freely associated states (FM/MH/PW) submitted under `US`
  are preserved and flagged (AMBIGUOUS). ISO codes such as `PR` or `GU` are *not* remapped to
  `US`; they return UNSUPPORTED_COUNTRY.

## Consequences
Callers holding USPS-style territory data (`country_code="US"`, state `GU`) get standard
processing for AS/GU/MP/VI. Callers holding ISO-style data (`country_code="GU"`) must make an
explicit choice.
