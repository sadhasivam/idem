# ADR-0007: Algorithm registry, linkage contracts and early resolution subset

* Status: Accepted (2026-12-10). Delivered in idem 0.3.0.

## Decisions
* **Registry**: `idem.algorithms` is an immutable registry built from explicit references in
  `catalog.py`. There is no dynamic import or plugin discovery, and planned algorithms are never
  registered. Metadata covers id, version, category, direction, range, symmetry, determinism,
  languages, Unicode semantics, typed parameters, empty/missing semantics, complexity, backend,
  dependencies and security suitability. `create()` validates parameter types and ranges. Short
  ids must be unique (`levenshtein` is ambiguous and raises).
* **Scales**: similarities are in [0, 1], higher is more similar. Distances are raw edit counts,
  lower is more similar, and are paired with an explicit `similarity.*` normalization
  (`1 - d / max(len)`, both empty → 1.0). Token "ratio" functions use 0..1, not 0..100, and claim
  no RapidFuzz equivalence.
* **Symmetry is declared, not assumed**: Ratcliff–Obershelp and the ratio functions built on it
  are marked asymmetric, because tie-breaking depends on argument order (verified by test).
* **Records**: `RecordKey(source, record_id)` is caller-supplied, stable and source-qualified.
  Duplicate or missing ids raise. Empty strings are treated as missing.
* **Blocking**: null and empty keys never form blocks. Every candidate keeps the ids of the rules
  that proposed it. Oversized blocks either fail or are skipped *and reported*. A
  `max_candidates` limit raises instead of truncating. Dedupe pairs are canonical and exclude
  self-pairs.
* **Matching**: the weighted score is Σwᵢsᵢ / D with an explicit missing-value policy
  (`renormalize`, `penalize`, `abstain`) and a `min_weight_fraction`. Only [0, 1] pairwise
  similarities may be weighted. The score type is `weighted_similarity` with model version
  `weighted-similarity/1`. It is never presented as a probability. Decisions come only from an
  explicit `DecisionPolicy`.
* **Resolution (early 0.5 subset)**: union-find with deterministic roots; unconstrained connected
  components (conflicts reported); constrained single linkage (cannot-link merges refused);
  complete and average linkage over all scored pairs (missing pair = 0); and Hungarian
  one-to-one assignment with forbidden edges and optional non-assignment. Transitive merges are
  flagged. The representative record is the smallest key. The caller owns durable ids.

## Consequences
* Each registered function is directly callable and also usable through the registry; the web
  layer builds its controls from this metadata.
* Hierarchical dendrograms, general-graph maximum weight matching and DBSCAN remain planned.
