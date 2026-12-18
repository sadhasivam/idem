# Feature backlog with acceptance criteria

> Status (idem 0.4.0): all 0.2 and 0.3 items below are delivered, and the 0.4 P0 and P1 scope
> (see `docs/probabilistic.md`) is delivered. The remaining 0.4 items are listed in the roadmap matrix.
> Status (idem 0.3.0, historical): all 0.2 and 0.3 items below are delivered. Of the 0.5 items, union-find,
> connected components, constrained single/complete/average linkage, must-link/cannot-link and
> Hungarian assignment are delivered early. Remaining open items: 0.1 follow-ups, 0.4, the rest
> of 0.5 (dendrogram output, general maximum weight matching) and 0.6. The live status is
> `docs/roadmap-matrix.md`. Per-algorithm specifications for delivered items are in
> `docs/algorithms.md`; complexity benchmarks per algorithm are not yet in `benchmarks/`
> (follow-up).

## Definition of done (applies to every algorithm)
1. A written spec in `docs/algorithms/<id>.md`: formula, parameters and defaults, input/output
   types, units, range, direction (distance vs similarity), symmetry, determinism, behaviour on
   missing and empty input, Unicode semantics (code points unless stated otherwise),
   complexity, provenance and references.
2. A direct function **and** a registry entry (`idem.algorithms`, from 0.2) whose metadata is
   tested against actual behaviour (range, symmetry, determinism).
3. Known-answer tests from published sources where they exist, plus an independent
   differential test (a second implementation or an established library, used in tests only).
4. Property tests only for properties the algorithm actually guarantees (e.g. no symmetry
   test for Tversky).
5. Edge cases: empty, missing (`None` is never an exact match by default), Unicode
   (combining marks, astral characters), adversarially long inputs, numeric tolerance.
6. A complexity benchmark in `benchmarks/` with the methodology reported.
7. A runnable example. Matrix row updated. CHANGELOG entry.

## 0.1 follow-ups
| ID | Item | Acceptance criteria |
|---|---|---|
| B-0.1-1 | Optional pandas adapter (`idem-er[pandas]`) | Core never imports pandas (static test). Adapter maps DataFrame rows with `AttributeMapping`, preserves string dtype and leading zeros, isolates per-row errors |
| B-0.1-2 | Partner confirmation of the token encoding | Written confirmation from Stripe/D&B (Base64URL vs digits-only, case sensitivity); ADR-0005 updated |
| B-0.1-3 | ZIP+4 in address canonical identity | Product decision recorded. If changed: new canonical schema version, new KATs, migration note |
| B-0.1-4 | Legal review of Pub 28 table redistribution | Recorded in `manifest.json` |
| B-0.1-5 | Enterprise runtime confirmation | Supported Python/DBR versions recorded. CI matrix matches them |

## 0.2 - comparison, phonetics, registry
| Algorithm | Specific acceptance criteria |
|---|---|
| Registry (`idem.algorithms.list/describe/create`) | Immutable metadata. Explicit registration only (no dynamic import from config). Planned algorithms are never registered |
| `compare_pair(left, right, policy)` | Per-field raw value, normalized score, missingness, algorithm id/version/params. No decision field |
| Diacritic folding | Opt-in. NFD + removal of Mn marks, documented exceptions (e.g. `ø`, `ß`, `đ`). Never applied to canonical identity |
| Character / token n-grams | Padding policy and n parameter documented. Multiset output. Empty → empty |
| Exact | Configurable case/normalization pre-step. `None` handling per policy |
| Hamming | Raises (or returns a documented sentinel) for unequal lengths. Code points |
| Levenshtein | Rolling-row DP, O(min(m,n)) memory. `max_distance` cutoff returns `max_distance+1`. Normalized similarity = 1 − d / max(len); empty/empty = 1.0 |
| Damerau–Levenshtein (unrestricted) | Test `CA`→`ABC` = 2 (OSA gives 3) |
| OSA | Same test → 3. Documented as not a metric |
| Jaro | Match window ⌊max(len)/2⌋−1. Empty/empty = 1.0, empty/non-empty = 0.0 |
| Jaro–Winkler | Prefix scale p=0.1 (p·ℓ ≤ 1), prefix cap 4, boost threshold 0.7. Published examples (MARTHA/MARHTA = 0.9611) |
| LCS subsequence / substring | Length plus normalized variant with a documented denominator |
| Ratcliff–Obershelp | Differential test against `difflib.SequenceMatcher(autojunk=False).ratio()` |
| Jaccard / Dice / Overlap / Cosine | Set vs multiset variants explicit. Tokenizer injectable. Empty/empty documented |
| Tversky | α, β parameters. Asymmetry tested |
| Token sort / set / partial ratio | Exact formulas documented. Differential tests vs RapidFuzz in the test environment, with documented differences; no equivalence claim |
| Character n-gram similarity | n and padding documented. Dice over n-gram multisets |
| Soundex | Published examples (Robert/Rupert R163, Tymczak T522, Pfister P236). ASCII letters only; others documented |
| Metaphone | Lawrence Philips 1990 rules. English only. Known-answer table |

## 0.3 - blocking and matching
| Algorithm | Specific acceptance criteria |
|---|---|
| Exact / composite / prefix / phonetic blocks | Null/empty keys excluded by default. Rule id kept for each candidate |
| Multi-pass | Union of passes, pairs deduplicated, all contributing rule ids kept |
| Sorted neighborhood | Window w, sort key and tie order documented. Recall measured on labelled synthetic data |
| Inverted index | Token-frequency cap with explicit policy (fail, review or alternate). Never silently drops |
| CandidateGenerator | Link-only and dedupe modes. Canonical pair order. No self-pairs. Reports block-size distribution, reduction ratio and oversized blocks. Iterator output. No Cartesian product except in bounded test mode |
| Deterministic rules | Every match reports the reasons (rule ids) |
| Weighted similarity | Rejects invalid weights. Missing policy ignore/renormalize, penalize or abstain. Returns contributions and effective denominator. INSUFFICIENT_EVIDENCE supported |
| Matcher | Pairwise and dataset APIs. Explicit top-k and threshold. Stable tie order. No forced 1:1 |

## 0.4 - advanced text, retrieval, comparison, phonetics, statistics
| Algorithm | Specific acceptance criteria |
|---|---|
| Script-aware transliteration | Declared scripts and languages. Opt-in. Licence-reviewed backend |
| SimHash | Feature weighting, 64-bit output, stable hash function documented. Not usable as an identifier |
| MinHash | k permutations, explicit seed policy, non-cryptographic hash documented. Jaccard estimate error tested |
| Needleman–Wunsch / Smith–Waterman | Scoring matrix and gap penalties as parameters. Known alignments. O(mn) documented |
| Weighted ratio | Precise IDEM definition first. Differential vs RapidFuzz WRatio with documented differences |
| TF-IDF cosine | Fitted, versioned corpus model. IDF formula and smoothing explicit. Unknown-token policy |
| Soft TF-IDF | Inner comparator and threshold θ explicit |
| Refined Soundex, Double Metaphone, NYSIIS, MRA, Daitch–Mokotoff, Cologne | Published known-answer tables. Declared language. Multi-code output where defined (DM, Double Metaphone) |
| Canopy / LSH / MinHash LSH | Thresholds, bands × rows and seeds explicit. Candidate-recall measurement |
| Fellegi–Sunter | Comparison levels, m/u per level, prior odds, smoothing, log2 weights. Raw weight, posterior and calibrated probability kept separate. Model artifact carries schema, version and training provenance |
| EM | Convergence diagnostics, iteration cap, documented independence assumptions, correlated-field test (city/ZIP) |
| Bayesian linkage, logistic regression, decision trees | Model scope defined first. Separate fit and predict. No untrusted deserialization. Entity-disjoint evaluation: precision, recall, PR-AUC, calibration |
| Optional Splink/DuckDB/RapidFuzz adapters | Version, licence and offline behaviour verified. Backend-parity differential tests |

## 0.5 - resolution
| Algorithm | Specific acceptance criteria |
|---|---|
| Union-Find / connected components | Deterministic output. Chaining risk reported (cluster diameter, weakest edge) |
| Must-link / cannot-link | Never merges A–C through B when cannot-link(A, C). Conflicts reported. Constraints contradicted by the transitive closure of must-link are rejected before resolution |
| Single / complete / average linkage, hierarchical | Distance definition and stopping criterion explicit. Dendrogram optional |
| Hungarian / maximum-weight matching | Unmatched allowed. Forbidden edges. Deterministic ties. Explicit objective. Must-link pairs are pre-assigned and keep one-to-one cardinality; incompatible must-links are rejected |
| Resolver | ACCEPT/REJECT/REVIEW/INSUFFICIENT_EVIDENCE. Explicit cardinality. Organization vs location vs association distinguished. Shared-address false-merge regression cases |

## 0.6 - advanced
| Algorithm | Specific acceptance criteria |
|---|---|
| Gradient boosting | Optional engine with licence review. Calibration. Feature-importance caveats |
| DBSCAN | Metric, ε, min_samples, noise label. Deterministic neighbour order |
| Catalog audit | Every row Done or Blocked with a documented reason |
