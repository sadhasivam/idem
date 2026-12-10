# V0.1 traceability matrix

| Requirement | Implementation | Tests | Limitations / notes |
|---|---|---|---|
| Global address contract (lines, UPU-style fields, language/script, absent vs empty, Unicode, leading zeros) | `contracts/address.py` | `test_contracts.py`, golden `zip-leading-zero`, `unicode-*` | No country-specific extension fields yet (not justified for US) |
| Structured fields vs lines; conflicts flagged | `us/standardizer.py` (ADR-0004) | golden `structured-*` | City/state/ZIP inside lines not parsed |
| Explicit country; no silent US | `address/processor.py` (ADR-0003) | golden `country-*`, `test_processor.py::test_default_country_is_explicit_policy` | |
| Unsupported country result | `processor.py` | `tests/contract/test_provider_contract.py::test_non_us_inputs_never_get_us_rules`, `examples/unsupported_country.py` | |
| Replaceable providers (Protocol, registry) | `address/protocols.py`, `address/registry.py` | `test_provider_contract.py` (test double), `examples/provider_replacement.py` | |
| Sanitization (NFC, control, whitespace, limits) | `address/sanitizer.py`, `limits.py` | `test_processor.py`, golden | Limits on raw code points |
| US normalization/standardization (suffix, directionals, units, states, ZIP, PO box, special formats) | `address/providers/us/*` | golden (73 cases), `test_us_provider.py`, idempotence tests | `docs/us-address-rules.md` |
| Structural validation; verification NOT_PERFORMED | `us/validator.py`, `contracts/result.py` | golden (every case asserts verification) | |
| Versioned bundled rule tables with provenance | `us/rules/*.json`, `manifest.json`, `tools/build_us_rules.py` | `test_us_provider.py::test_rules_tables_loaded`, `test_privacy_offline.py::test_rule_data_is_packaged`, wheel install test | Legal redistribution review pending |
| Organization normalization (conservative; legal suffix opt-in) | `organization/normalizer.py` | `test_organization.py` | US English legal forms only |
| Canonical serialization (versioned, null semantics, domain separation) | `identity/canonicalizer.py`, `docs/token-spec.md` | `test_canonicalizer.py` (exact bytes) | |
| 12-char HMAC-SHA-256 Base64URL tokens; customer/source/address/entity-address | `identity/tokenizer.py` | `test_tokenizer.py` (KATs, RFC 4231, format, determinism, key/namespace/type separation) | Encoding pending partner confirmation |
| Key policy (bytes, ≥ 32) and identifier policy (NFC, case-sensitive, reject whitespace) | `tokenizer.py`, `canonicalizer.py` | `test_tokenizer.py`, `test_canonicalizer.py` | |
| Standalone customer token without address | `Tokenizer.customer` | `test_tokenizer.py::test_customer_token_needs_no_address_processing`, `examples/customer_tokens.py` | |
| Composed D&B preparation (known shipper, shipment, recipient, unknown recipient) | `preparation.py` | `test_preparation.py`, `examples/dnb_preparation.py` | |
| Batch: lazy, ordered, per-record isolation, fail-fast, duplicates | `preparation.py` | `test_preparation.py::test_batch_*`, `test_duplicate_policies` | |
| Attribute mapping and streaming CSV | `mapping/` | `test_mapping.py` | pandas adapter pending (B-0.1-1) |
| Evidence: rule ids, severities, versions, correlation id | `evidence.py`, `contracts/result.py`, `docs/rules.md` | `test_contracts.py`, `test_docs_sync.py`, `test_processor.py::test_versions_reported` | |
| Privacy: no raw values in repr/errors/logs; no secrets | all | `tests/integration/test_privacy_offline.py` | Caller must not log standardized values |
| Offline / no Spark / no network / stdlib-only | all | `test_privacy_offline.py` (static imports, sockets disabled) | |
| Wheel with rule data and `py.typed`; offline install; Python 3.11/3.12/3.14 | `pyproject.toml`, `scripts/check.sh` | clean venv install with `--no-index`, full suite run against the installed wheel | See README "Verification" |
| Benchmarks | `benchmarks/bench_preparation.py`, `docs/benchmarks.md` | - | Single workstation measurement |
| Databricks consumption example | `docs/databricks.md` | not executed | Requires approved Artifactory and secret scopes |
