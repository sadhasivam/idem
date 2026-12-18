# IDEM architecture (0.4)

IDEM is an **algorithm-first library**: every operation can be called on its own, and the
composed `EntityPreparer` is optional. It is one capability inside a future Knowledge Graph
Platform. It does **not** store data, build graphs, serve requests or orchestrate jobs.

## Layers

| Layer | Package | Responsibility |
|---|---|---|
| Contracts | `idem.contracts`, `idem.evidence`, `idem.errors` | Immutable typed inputs/results, status semantics, rule catalog, exceptions |
| Text primitives | `idem.text` | NFC/NFD/NFKC/NFKD, casefold, whitespace, control/invisible characters, token substitution |
| Address orchestration (country-neutral) | `idem.address` (`processor`, `sanitizer`, `registry`, `protocols`) | Sanitize, resolve country, dispatch to provider, assemble results |
| Country providers | `idem.address.providers.us` | US lexer, bounded parser, standardizer, structural validator, versioned rule tables |
| Organization | `idem.organization` | Conservative name normalization; opt-in legal-suffix policy |
| Identity | `idem.identity` | Versioned canonical serialization, HMAC-SHA-256 12-char tokens |
| Composition | `idem.preparation` | `EntityPreparer.prepare` / `prepare_batch` |
| Adapters | `idem.mapping` | `AttributeMapping`, `map_rows`, streaming `read_csv` |
| Algorithms (0.2) | `idem.algorithms`, `idem.similarity`, `idem.phonetics` | Registry metadata and configured instances; direct comparison and phonetic functions |
| Linkage (0.3) | `idem.contracts.linkage`, `idem.blocking`, `idem.matching`, `idem.evaluation` | Records, candidate generation, weighted and rule-based matching, decision bands, evaluation |
| Resolution (0.5 subset) | `idem.resolution` (`adapters`: decisions to edges, 0.4) | Union-find, constrained and linkage clustering, Hungarian assignment; probability edges only through explicit score selection |
| Comparison (0.4) | `idem.comparison` | Ordered comparison levels, `Comparator`, typed vectors with fingerprints |
| Probabilistic (0.4) | `idem.probabilistic` | Fellegi–Sunter model and artifacts, labelled and penalized-EM estimation, term-frequency adjustment, scoring engine |
| Similarity and phonetics (0.4) | `idem.similarity.tfidf`, `idem.similarity.soft_tfidf`, `idem.phonetics.nysiis`, `idem.phonetics.double_metaphone` | Fitted TF-IDF and soft TF-IDF; NYSIIS and Double Metaphone |
| Matching engines (0.4) | `idem.matching.engine` | `MatchingEngine` and `ScoredPair` protocols for injected engines |
| Workbench (optional) | `idem.web` | IDEM Lab (NiceGUI); consumer only, `web` extra |

Dependency direction: contracts ← text ← address/organization ← identity ← preparation;
text ← similarity/phonetics ← algorithms ← blocking ← matching ← resolution; comparison ← probabilistic
← resolution.adapters. Nothing in the core imports `idem.web`.
`identity` never imports address *processing*; it only reads `AddressResult` contracts. A
customer token can be produced without any address code running (this is tested).

## Flow

```mermaid
flowchart TD
    A[Caller record] --> B[Type-checked contract]
    B --> C[Sanitize: limits, NFC, control chars, whitespace]
    C --> D{Country explicit or explicit default?}
    D -- no --> F1[FAILED ADDR.COUNTRY.MISSING]
    D -- yes --> E{Provider registered?}
    E -- no --> F2[UNSUPPORTED_COUNTRY]
    E -- yes --> G[Provider: lex, parse, standardize]
    G --> H[Provider: structural validation]
    H --> I{SUCCESS and VALID?}
    I -- yes --> J[Optional canonical payload + HMAC token]
    I -- no --> K[Address token skipped, reason recorded]
    J --> L[Result + evidence + versions]
    K --> L
```

## Status semantics

* **Operation status**: `SUCCESS`, `PARTIAL` (output produced, but something was preserved
  unprocessed or a requested output was skipped), `FAILED` (no usable output),
  `UNSUPPORTED_COUNTRY`.
* **Validation status**: derived only from issue severity. Any `ERROR` → `INVALID`. Otherwise
  any `WARNING` → `AMBIGUOUS`. Otherwise `VALID`. `NOT_PERFORMED` when validation did not run.
* **Verification status**: always `NOT_PERFORMED` in 0.1.
* **Address tokens** need `SUCCESS` + `VALID`. Partial or ambiguous output is never tokenized.

### Partial success

A `PARTIAL` address result still contains a `StandardizedAddress`. Components that could not be
processed are kept as normalized text (for example `delivery_lines` with `address_type=UNKNOWN`),
and the issues say why. Callers may display or route these records, but must not treat them as
canonical identity.

### Errors vs data quality

Expected data problems are reported through result statuses and issues. Exceptions
(`InputTypeError`, `ConfigurationError`, `KeyPolicyError`, `CanonicalizationError` when a token
is requested directly for bad input, `MappingError`) indicate programmer or configuration
errors. Exception messages name fields, never values.

## Batch semantics

`EntityPreparer.prepare_batch(records, fail_fast=False, duplicates=IGNORE)`:

* lazy generator; output order matches input order; exactly one result per input;
* produces the same results as calling `prepare` on each record;
* `fail_fast=False`: an unexpected exception on one record becomes a `FAILED` result with
  `PREP.RECORD_ERROR` (exception type only); `True`: re-raises;
* duplicates: `IGNORE` uses constant memory; `FLAG` and `REJECT` keep one entry per distinct
  `(source_namespace, source_record_id)` they have seen;
* no internal parallelism. Callers parallelize (for example with Spark `mapPartitions`).

`AddressProcessor.validate_batch` and `idem.mapping.map_rows`/`read_csv` follow the same
lazy, ordered, per-record-isolation model.

## Extension points

* **Providers**: any object satisfying `idem.address.AddressProvider`. Register it with
  `ProviderRegistry.default().with_provider(p)` and pass the registry to `AddressProcessor`.
  Registries are immutable values; there is no global registry.
* **Organization policy**: `OrganizationNamePolicy(legal_suffix=...)`.
* **Limits**: `InputLimits`.

Linkage design decisions: ADR-0007. IDEM Lab: ADR-0008 and `docs/web.md`. Remaining roadmap:
`docs/roadmap-matrix.md`.
