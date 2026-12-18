# IDEM - Entity Resolution & Identity SDK

> Different representations. Same identity.

IDEM (`idem-er`, import `idem`) is a vendor-neutral, offline, pure-Python SDK for entity
preparation, opaque identity and entity resolution. It is one capability of a future Knowledge
Graph Platform. It is not a graph store, a service or a pipeline engine.

**Release 0.4.0** provides:

| Area | Since | What |
|---|---|---|
| Address preparation | 0.1 | Global contracts with a **US provider only**: sanitize, normalize, standardize (USPS Pub 28), structural validation. Verification is always `NOT_PERFORMED` |
| Organization names | 0.1 | Conservative normalization; legal-suffix abbreviation only by opt-in |
| Opaque identification | 0.1 | HMAC-SHA-256 → 12-character Base64URL tokens (customer, source record, address, entity-address) |
| Algorithm registry | 0.2 | `idem.algorithms`: discovery, metadata, typed parameters, configured instances |
| Comparison | 0.2 | 19 similarities and 4 distances (Levenshtein, Damerau–Levenshtein, OSA, Jaro(-Winkler), LCS, Ratcliff–Obershelp, Jaccard, Dice, overlap, cosine, Tversky, token sort/set/partial ratio, n-gram) |
| Phonetics | 0.2, 0.4 | Soundex, Metaphone (0.2); NYSIIS and Double Metaphone with primary/alternate codes (0.4). English-first; see the caveats in `docs/probabilistic.md` |
| Blocking | 0.3 | Exact, composite, prefix, phonetic, multi-pass, sorted neighborhood, inverted index; provenance, statistics, recall |
| Matching | 0.3 | Deterministic rules, weighted similarity with explicit missing-value policies, decision bands, evaluation |
| Comparison levels | 0.4 | Ordered, categorical levels per field pair; missing kept separate; reproducible fingerprints |
| Probabilistic matching | 0.4 | Fellegi–Sunter posterior probabilities with explicit prior scope; labelled and penalized-EM estimation (multi-start, convergence status); term-frequency adjustment; JSON artifacts with integrity checks |
| Advanced similarity | 0.4 | TF-IDF cosine and soft TF-IDF over a fitted corpus (sparse, one-to-one alignment) |
| Evaluation | 0.4 | Held-out, entity-disjoint evaluation: confusion metrics, ROC/PR, Brier, reliability, three recall figures |
| Resolution | 0.5 subset (early) | Union-find, connected components, constrained single linkage, complete and average linkage, Hungarian assignment |
| IDEM Lab | optional | Local web workbench (`idem-er[web]`) |

Not yet implemented: approximate blocking (LSH, MinHash, canopy), supervised classifiers, DBSCAN,
Splink/DuckDB/RapidFuzz adapters, and the other planned algorithms. See
[docs/roadmap-matrix.md](docs/roadmap-matrix.md).

Python ≥ 3.11 · **zero runtime dependencies for the core** · no network, telemetry, logging or
file writes.

## Install
```bash
uv pip install idem_er-0.4.0-py3-none-any.whl        # core; works offline (or: pip install ...)
uv pip install "idem_er-0.4.0-py3-none-any.whl[web]"  # + IDEM Lab (NiceGUI, Plotly)
```

## Quick start

### Address (no key needed)
```python
from idem import AddressProcessor
from idem.contracts import Address

result = AddressProcessor().validate(Address(
    address_lines=("123 North Main Street, Apartment 4B",),
    locality="Philadelphia", administrative_area="Pennsylvania",
    postal_code="19103", country_code="US",
))
result.standardized.delivery_lines       # ('123 N MAIN ST APT 4B',)
result.status, result.validation_status  # SUCCESS, VALID  (verification NOT_PERFORMED)
```

### Standalone customer token (no address)
```python
from idem import Tokenizer

tokenizer = Tokenizer(key=secret_key_bytes, key_version="1", namespace="stripe.customer")
tokenizer.customer("C00123").value      # 12-character token; store key_version separately
```

### Comparison and the registry
```python
from idem.similarity import jaro_winkler, levenshtein
from idem import algorithms

jaro_winkler("WALMART", "WALMATR")       # 0.9714...
levenshtein("WALMART", "WALMATR")        # 2
algorithms.list(category="similarity")
algorithms.describe("jaro_winkler").parameters
algorithms.create("jaro_winkler", prefix_weight=0.1)("ACME CORP", "ACME CORPORATION")
```

### Blocking, matching, resolution
```python
from idem.contracts import make_records
from idem.blocking import ExactBlock, PrefixBlock
from idem.matching import Matcher, FieldComparison, DecisionPolicy
from idem.resolution import Resolver, ResolutionPolicy, edges_from_scores

left = make_records(crm_rows, source="crm", id_field="id", fields=["name", "postal_code"])
right = make_records(ship_rows, source="shipments", id_field="id", fields=["name", "postal_code"])
matcher = Matcher([FieldComparison("name", "jaro_winkler", weight=0.7),
                   FieldComparison("postal_code", "exact", weight=0.3)], missing_policy="renormalize")
result = matcher.match(left, right, blocking=[ExactBlock("postal_code"), PrefixBlock("name", 4)])
decide = DecisionPolicy(accept=0.9, review=0.75).decide          # your policy, not a probability
clusters = Resolver(ResolutionPolicy("single_linkage", threshold=0.9)).resolve(
    [r.key for r in left + right], edges_from_scores(result.scores)).clusters
```

### Probabilistic linkage (0.4)
```python
from idem.comparison import AtLeast, Comparator, ComparisonSpec, Exact, Level
from idem.probabilistic import EMConfig, FellegiSunterEngine, fit_em
from idem.matching import DecisionPolicy
from idem.resolution import decisions_to_edges

comparator = Comparator([
    ComparisonSpec("name", (Level("exact", Exact()), Level("near", AtLeast(0.92)),
                            Level("other", None)), "similarity.jaro_winkler"),
    ComparisonSpec("postal_code", (Level("exact", Exact()), Level("other", None)), "similarity.exact"),
])
vectors = list(comparator.compare(candidates, records))                  # candidates from blocking
result = fit_em(comparator, vectors, config=EMConfig(estimate_prior=True, starts=3),
                prior_scope="candidate_population")                      # no ground truth used
model = result.model                                                     # check result.status and warnings
scores = FellegiSunterEngine(model).score(candidates, records)
policy = DecisionPolicy(accept=0.95, review=0.5, score_type="fs_posterior_probability",
                        reviewed_fingerprint=model.fingerprint)          # thresholds are your policy
edges = decisions_to_edges(scores, policy).edges                        # ACCEPT only; REVIEW excluded
```
Posterior probabilities are only as good as the prior scope and parameters. Evaluate on held-out
labels before using them; see [docs/probabilistic.md](docs/probabilistic.md).

### Composed D&B-style preparation
See [`examples/dnb_preparation.py`](examples/dnb_preparation.py). All examples use synthetic data.

## IDEM Lab
```bash
python -m idem.web --host 127.0.0.1 --port 8080      # then open http://127.0.0.1:8080
```
IDEM Lab has 18 workbench screens (Overview, Text, Address, Organization, Canonicalization,
Opaque ID, Similarity, Phonetics, Catalog, Blocking, Matching, Resolution, Benchmarks and, for
0.4, End-to-end demo, Comparison levels, Model & EM, Match inspector and Evaluation), all
backed by real SDK calls, plus a **Docs** page that renders this repository's `docs/`
(architecture, ADRs, specifications, roadmap). It runs on loopback only, works offline and keeps state in memory per browser tab.
See [docs/web.md](docs/web.md) and [media/screenshots/](media/screenshots/).

## Key semantics
* The country must be explicit. US rules are never applied to other countries.
* Ambiguous input is preserved and flagged, never guessed. Address tokens need `SUCCESS` +
  `VALID`.
* Similarity scores are not match probabilities. Matching thresholds are caller policy. Graph
  connectivity alone is not proof of identity.
* Tokens are pseudonymous and not proof of a match. The caller owns crosswalks and durable
  entity ids.

## Documentation
| Topic | File |
|---|---|
| Architecture, status and batch semantics | [docs/architecture.md](docs/architecture.md) |
| Decisions | [docs/adr/](docs/adr/) |
| Algorithm specifications (generated from the registry) | [docs/algorithms.md](docs/algorithms.md) |
| Token specification and KATs | [docs/token-spec.md](docs/token-spec.md) |
| US behaviour and limitations | [docs/us-address-rules.md](docs/us-address-rules.md) |
| Rule catalog | [docs/rules.md](docs/rules.md) |
| Threat model | [docs/threat-model.md](docs/threat-model.md) |
| Backlog and acceptance criteria | [docs/backlog.md](docs/backlog.md) |
| Roadmap matrix | [docs/roadmap-matrix.md](docs/roadmap-matrix.md) |
| V0.1 traceability | [docs/traceability-v0.1.md](docs/traceability-v0.1.md) |
| IDEM Lab | [docs/web.md](docs/web.md) |
| Databricks usage (example) | [docs/databricks.md](docs/databricks.md) |
| Probabilistic linkage (0.4) | [docs/probabilistic.md](docs/probabilistic.md) |
| Benchmarks | [docs/benchmarks.md](docs/benchmarks.md) |

## Development
```bash
uv pip install --python .venv/bin/python -e ".[dev,web,browser-test]"
.venv/bin/python -m pytest -q
PYTHON=.venv/bin/python scripts/check.sh "$(uv python find 3.11)" "$(uv python find 3.12)" .venv/bin/python
```

## Open questions (need a product or partner decision)
1. Partner confirmation of the 12-character Base64URL token encoding.
2. Should the address canonical identity include ZIP+4? It currently does.
3. Which enterprise Python / Databricks runtime versions must be supported?
4. Legal confirmation of redistribution terms for the Pub 28-derived tables.
5. Internal name availability of `idem-er` / `idem`, and approval of the `web` extra's
   transitive dependencies for Artifactory.

Artifactory publishing and enterprise deployment have **not** been done.
