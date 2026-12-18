# Roadmap and catalog completion matrix

Status: **Done** (implemented, tested, in the wheel) · **Done (early)** (roadmap 0.5 item delivered in 0.3.0) · **Planned** (no code exists). Release column: the roadmap release that introduced the item. Backend: `py` native Python, `stdlib` standard library, `opt:<x>` optional extra.

Per-algorithm specifications for registered algorithms: `docs/algorithms.md` (generated from the registry). Tests: `tests/unit/test_similarity.py`, `test_phonetics_registry.py`, `test_linkage.py` and the 0.1 suites.

## Capability modules

| Module | Release | Status | Tests |
|---|---|---|---|
| Address preparation (US), organization normalization, identity tokens, preparation, mapping | 0.1 | Done | 0.1 suites |
| `idem.algorithms` registry (list/describe/create, typed parameters) | 0.2 | Done | `test_phonetics_registry.py` |
| `idem.similarity`, `idem.phonetics` | 0.2 | Done | `test_similarity.py`, `test_phonetics_registry.py` |
| `idem.contracts.linkage`, `idem.blocking`, `idem.matching`, `idem.evaluation` | 0.3 | Done | `test_linkage.py` |
| `idem.resolution` (subset) | 0.5 | Done (early) | `test_linkage.py` |
| `idem.comparison` (levels, vectors, fingerprints) | 0.4 | Done | `test_comparison.py` |
| `idem.probabilistic` (Fellegi–Sunter, labelled and EM estimation, term frequency, artifacts) | 0.4 | Done | `test_probabilistic_model.py`, `test_probabilistic_estimation.py`, `test_tfidf.py` |
| `idem.evaluation` probabilistic metrics, splits and recall figures | 0.4 | Done | `test_evaluation_probabilistic.py` |
| `idem.matching.engine` protocols; `DecisionPolicy` score-type binding | 0.4 | Done | `test_decisions_resolution.py` |
| `idem.resolution.decisions_to_edges` (probability bridge) | 0.4 | Done | `test_decisions_resolution.py` |
| Differential checks: Splink 5.0.0 (Fellegi–Sunter), Abydos 0.5.0 (NYSIIS, Double Metaphone) | 0.4 | Done (optional dev tests) | `tests/differential/` (skipped unless installed) |
| Optional Splink / DuckDB / RapidFuzz runtime adapters | 0.4 | Planned | — |
| IDEM Lab (`idem.web`, optional `web` extra) | — | Done | `tests/web/` |
| IDEM Lab probabilistic screens (0.4) | 0.4 | Done | `tests/web/test_probabilistic_ui.py`, `test_adapters_probabilistic.py` |

## Algorithm catalog

| Family | Algorithm | Release | Backend | Status | Notes |
|---|---|---|---|---|---|
| Text | NFC, NFD, NFKC, NFKD | 0.1 | stdlib | Done |  |
| Text | Casefold | 0.1 | stdlib | Done |  |
| Text | Whitespace normalization | 0.1 | py | Done |  |
| Text | Contextual punctuation | 0.1 | py | Done | Provider/organization specific |
| Text | Dictionary substitution | 0.1 | py | Done |  |
| Text | Tokenization (whitespace) | 0.1 | py | Done |  |
| Text | Diacritic folding | 0.2 | py | Done | Lossy; opt-in (`idem.text.fold_diacritics`) |
| Text | Character n-grams | 0.2 | py | Done | `idem.text.char_ngrams`, U+0002/U+0003 padding |
| Text | Token n-grams | 0.2 | py | Done | `idem.text.token_ngrams` |
| Text | Script-aware transliteration | 0.4 | opt (TBD) | Planned | Needs library/licence review |
| Opaque identification | HMAC-SHA-256 12-char Base64URL | 0.1 | stdlib | Done |  |
| Retrieval signatures | SimHash | 0.4 | py | Planned | Not an identifier. Out of 0.4 P0/P1 scope |
| Retrieval signatures | MinHash | 0.4 | py | Planned | Out of 0.4 P0/P1 scope |
| Character comparison | Exact | 0.2 | py | Done | `similarity.exact` |
| Character comparison | Hamming | 0.2 | py | Done | Equal lengths required |
| Character comparison | Levenshtein | 0.2 | py | Done | Rolling row, cutoff sentinel |
| Character comparison | Unrestricted Damerau–Levenshtein | 0.2 | py | Done | Lowrance–Wagner; CA/ABC = 2 |
| Character comparison | Optimal string alignment | 0.2 | py | Done | CA/ABC = 3 |
| Character comparison | Jaro | 0.2 | py | Done |  |
| Character comparison | Jaro–Winkler | 0.2 | py | Done | p ≤ 0.25, prefix ≤ 4, boost 0.7 |
| Character comparison | Longest common subsequence | 0.2 | py | Done |  |
| Character comparison | Longest common substring | 0.2 | py | Done |  |
| Character comparison | Ratcliff–Obershelp | 0.2 | py | Done | = difflib (autojunk off); asymmetric |
| Sequence alignment | Needleman–Wunsch | 0.4 | py | Planned |  |
| Sequence alignment | Smith–Waterman | 0.4 | py | Planned |  |
| Token/vector | Jaccard | 0.2 | py | Done | Set or multiset |
| Token/vector | Sørensen–Dice | 0.2 | py | Done | Set or multiset |
| Token/vector | Overlap coefficient | 0.2 | py | Done |  |
| Token/vector | Cosine | 0.2 | py | Done | Token counts |
| Token/vector | Tversky | 0.2 | py | Done | Asymmetric |
| Token/vector | Token sort ratio | 0.2 | py | Done | No RapidFuzz equivalence claimed |
| Token/vector | Token set ratio | 0.2 | py | Done | No RapidFuzz equivalence claimed |
| Token/vector | Partial ratio | 0.2 | py | Done | Exhaustive windows; ≤ 1000 code points |
| Token/vector | Character n-gram similarity | 0.2 | py | Done | Dice over n-gram multisets |
| Advanced comparison | Weighted ratio | 0.4 | py, opt:rapidfuzz | Planned | Definition needed first |
| Advanced comparison | TF-IDF cosine | 0.4 | py | Done | Fitted corpus (`idem.similarity.TfidfModel`); registry metadata only |
| Advanced comparison | Soft TF-IDF | 0.4 | py | Done | One-to-one alignment (documented deviation from Cohen et al.); `idem.similarity.soft_tfidf.SoftTfidf` |
| Phonetics | Soundex | 0.2 | py | Done | American Soundex; English |
| Phonetics | Metaphone | 0.2 | py | Done | Original Philips rules; English |
| Phonetics | Refined Soundex | 0.4 | py | Planned |  |
| Phonetics | Double Metaphone | 0.4 | py | Done | Primary and alternate codes; English-first; golden + optional Abydos check |
| Phonetics | NYSIIS | 0.4 | py | Done | Original rules only; golden + optional Abydos check |
| Phonetics | Match Rating Approach | 0.4 | py | Planned |  |
| Phonetics | Daitch–Mokotoff Soundex | 0.4 | py | Planned |  |
| Phonetics | Cologne Phonetics | 0.4 | py | Planned |  |
| Blocking | Exact | 0.3 | py | Done | `ExactBlock` |
| Blocking | Composite | 0.3 | py | Done | `CompositeBlock` |
| Blocking | Prefix | 0.3 | py | Done | `PrefixBlock` |
| Blocking | Phonetic | 0.3 | py | Done | `PhoneticBlock` (first token) |
| Blocking | Multi-pass | 0.3 | py | Done | `CandidateGenerator` union with provenance |
| Blocking | Sorted neighborhood | 0.3 | py | Done | `SortedNeighborhood` |
| Blocking | Inverted index | 0.3 | py | Done | `InvertedIndexBlock`; oversized policy |
| Approximate blocking | Canopy clustering | 0.4 | py | Planned |  |
| Approximate blocking | Locality-sensitive hashing | 0.4 | py | Planned |  |
| Approximate blocking | MinHash LSH | 0.4 | py | Planned |  |
| Matching | Deterministic rules | 0.3 | py | Done | `DeterministicMatcher` with reasons |
| Matching | Weighted similarity | 0.3 | py | Done | `Matcher`; renormalize/penalize/abstain |
| Statistical matching | Fellegi–Sunter | 0.4 | py, opt:splink | Done | Native; optional Splink differential check (22 pairs) |
| Statistical matching | Expectation maximization | 0.4 | py | Done | Penalized (MAP) EM, multi-start, label-switch check; no ground truth |
| Statistical matching | Bayesian record linkage | 0.4 | opt (TBD) | Planned |  |
| Statistical matching | Logistic regression | 0.4 | py / opt | Planned |  |
| Statistical matching | Decision trees | 0.4 | py / opt | Planned |  |
| Advanced matching | Gradient boosting | 0.6 | opt (TBD) | Planned |  |
| Resolution | Union-Find | 0.5 | py | Done (early) | Deterministic roots |
| Resolution | Connected components | 0.5 | py | Done (early) | Reports cannot-link conflicts |
| Resolution | Single linkage | 0.5 | py | Done (early) | Constrained (cannot-link refused) |
| Resolution | Complete linkage | 0.5 | py | Done (early) | Agglomerative; missing pair = 0 |
| Resolution | Average linkage | 0.5 | py | Done (early) | Agglomerative; missing pair = 0 |
| Resolution | Hierarchical clustering | 0.5 | py | Planned | Dendrogram output not implemented |
| Resolution | Hungarian assignment | 0.5 | py | Done (early) | Forbidden edges, unmatched allowed, must-link pre-assignment; sparse component-wise, `max_assignment_size` per component (default 400) |
| Resolution | Maximum weight matching | 0.5 | py | Planned | General graphs (blossom); bipartite case covered by Hungarian |
| Resolution | DBSCAN | 0.6 | py | Planned |  |

Totals: 52 Done (incl. early 0.5 items), 20 Planned, 0 Blocked (algorithm catalog rows only).
