# Benchmarks

Harness: `benchmarks/bench_preparation.py` (synthetic data, seed 20261210). Re-run on your
target hardware; these numbers are not guarantees.

## 2026-12-10 - developer workstation
* idem 0.1.0, CPython 3.14.10, macOS 27.2.1 arm64, 14 logical CPUs, single thread.
* 50,000 records: 35,018 street, 7,515 PO box, 4,895 rural route (preserved/flagged), 2,572
  unsupported country (FR). 35,040 have an organization name.

| Operation | Throughput | p50 | p99 |
|---|---|---|---|
| `AddressProcessor.validate` | 41,865 rec/s | 23.7 µs | 35.2 µs |
| `Tokenizer.customer` | 284,508 rec/s | 3.3 µs | 4.5 µs |
| `EntityPreparer.prepare` (3 token types) | 20,917 rec/s | 49.2 µs | 71.1 µs |

Streaming `prepare_batch` over a generator: about 11 KiB peak traced (tracemalloc) memory for
50,000 records. Memory does not grow with batch size when `DuplicatePolicy.IGNORE` is used.

Extrapolation such as "12M records ≈ 10 single-core minutes" is arithmetic, not a measurement.
Measure on the target cluster.

## Blocking, matching and resolution (separate stages)
Harness: `benchmarks/bench_linkage.py --sizes 2000,10000,20000,50000,100000 --linkage-max-nodes 10000`
(seed 20261210). Address preparation is **not** included; see the section above.

* Run on 2026-12-10: idem 0.3.0, CPython 3.14.10, macOS 27.2.1 arm64, 14 logical CPUs, single
  thread. Other work ran on the machine during part of the run, so treat sub-second
  differences as noise.
* Data: N left + N right synthetic organization records (name, street, city, postal code).
  40% of right records are noisy duplicates of left records (suffix and street abbreviations,
  case, adjacent-character typos, about 10% missing postal codes); the rest are new. Postal
  codes are Zipf-skewed (s = 0.6 over N/5 codes).
* Blocking: `ExactBlock("postal_code")` + `PrefixBlock("name", 6)`. Matching: weighted
  Jaro–Winkler name 0.5, token-sort street 0.2, exact city 0.1, exact postal code 0.2,
  renormalize. Matching streams `Matcher.iter_scores(min_score=0.75)`, and the kept pairs are
  the resolution edges. Resolution threshold 0.85.
* Times are wall clock without tracing. Peak memory comes from a separate `tracemalloc` run
  (Python allocations only).

| N per side | Candidates | Reduction | Blocking recall (missed) | Blocking | Blocking peak | Matching | Pairs/s | Matching peak |
|---|---|---|---|---|---|---|---|---|
| 2,000 | 27,203 | 99.320% | 0.9900 (8) | 0.04 s | 4.7 MiB | 0.65 s | 41,760 | 0.6 MiB |
| 10,000 | 243,431 | 99.757% | 0.9918 (33) | 0.35 s | 41.7 MiB | 5.79 s | 42,068 | 3.4 MiB |
| 20,000 | 692,478 | 99.827% | 0.9918 (66) | 1.17 s | 110.4 MiB | 16.75 s | 41,333 | 6.9 MiB |
| 50,000 | 3,103,139 | 99.876% | 0.9927 (146) | 5.53 s | 565.7 MiB | 76.21 s | 40,717 | 18.4 MiB |
| 100,000 | 10,410,551 | 99.896% | 0.9922 (311) | 19.91 s | 1,677 MiB | 251.91 s | 41,327 | 39.4 MiB |

`compare_pair` latency (4 fields): p50 about 24 µs, p99 31–35 µs at every size.
Materialized `Matcher.score()` costs about 887 bytes per pair (206 MiB at 243k candidates,
586 MiB at 692k), so use `iter_scores` for large candidate sets.

| N per side | Resolution nodes / edges | connected_components | single_linkage + 50 cannot-link | one_to_one (component-wise) | average / complete linkage |
|---|---|---|---|---|---|
| 2,000 | 1,677 / 873 | 0.01 s | 0.01 s | 0.01 s | 1.04 s / 1.04 s |
| 10,000 | 8,544 / 4,564 | 0.04 s | 0.05 s | 0.06 s | 29.0 s / 28.9 s |
| 20,000 | 17,232 / 9,376 | 0.10 s | 0.10 s | 0.18 s | not run (> 10,000 nodes) |
| 50,000 | 43,964 / 24,921 | 0.31 s | 0.52 s | 0.44 s | not run |
| 100,000 | 89,614 / 53,424 | 1.29 s | 0.69 s | 0.95 s | not run |

Resolution peak memory: 1.2 MiB at 1,677 nodes up to 67 MiB at 89,614 nodes.

### Findings
* **Matching dominates** at about 41,000 pairs/s on one core. It scales with the candidate
  count, not the record count. Candidates per record grew from 7 to 52 across this range,
  because the skewed postal-code blocks grow with N. Blocking design, not scoring speed, is
  what keeps large runs feasible; check `evaluate_blocking` recall when tightening rules.
* **Blocking memory** grows with the number of candidates (about 170–190 bytes per candidate at
  the peak). 10.4M candidates peaked at 1.7 GiB. `max_candidates` caps it.
* **Average and complete linkage are the bottleneck**: about 29 s at 8.5k nodes, growing
  super-quadratically. The current agglomerative loop rescans all candidate edges on every
  merge. A priority-queue or nearest-neighbour-chain implementation is the obvious follow-up.
  Until then, keep these methods to small graphs or to connected components of the graph.
* Connected components, constrained single linkage and component-wise Hungarian scale near
  linearly: about 1 s at about 90k nodes.
* Extrapolating to 12M records would be arithmetic, not a measurement. Measure on the target
  hardware with production-like blocking keys.

## 2026-12-16 - probabilistic linkage (idem 0.4.0)
Harness: `benchmarks/bench_probabilistic.py --vectors 10000,100000 --tfidf-docs 20000 --repetitions 3 --memory`
(seed 20261216). Each stage is timed on its own; the best of three wall-clock runs is reported.
Peak memory is from a separate `tracemalloc` run (Python allocations only).

* Environment: idem 0.4.0, CPython 3.14.11, macOS 27.2.1 arm64, 14 logical CPUs, single thread. Other
  applications may have been running; treat small differences as noise.
* Data: synthetic comparison vectors drawn from known parameters (3 fields; 2 % of vectors have one
  missing field), so the EM result can be checked against the truth. TF-IDF data: seeded pseudo-words
  (5,000-word vocabulary with Zipf-like reuse) and noisy variants.
* Results: 18 distinct level patterns in both fits. Fits aggregate vectors by pattern before iterating, so
  EM iteration cost depends on the number of distinct patterns, not on N. Encoding each vector is linear.

| stage | size | time (s) | throughput | iterations / note | peak (KiB) |
|---|---|---|---|---|---|
| fit_em | 10,000 | 0.013 | 754,463 vectors/s | 15 iterations, CONVERGED, 18 distinct patterns | 2,451 |
| fit_labeled | 10,000 | 0.015 | 648,321 vectors/s | closed-world labels | |
| score (materialized) | 10,000 | 0.032 | 307,711 pairs/s | sorted list | 8,284 |
| score (streaming) | 10,000 | 0.024 | 415,661 pairs/s | nothing retained | |
| fit_em | 100,000 | 0.138 | 726,279 vectors/s | 17 iterations, CONVERGED, 18 distinct patterns | 25,892 |
| fit_labeled | 100,000 | 0.162 | 618,384 vectors/s | closed-world labels | |
| score (materialized) | 100,000 | 0.417 | 240,024 pairs/s | sorted list | 84,085 |
| score (streaming) | 100,000 | 0.238 | 419,941 pairs/s | nothing retained | |
| tfidf fit | 40,000 docs | 0.075 | 530,400 docs/s | vocabulary 4,954 | |
| tfidf cosine | 20,000 pairs | 0.127 | 157,976 pairs/s | sparse dict vectors | |
| soft tfidf | 2,000 pairs | 0.139 | 14,356 pairs/s | Jaro–Winkler inner, θ=0.9 | |

### Findings
* **EM and labelled fits** are dominated by encoding the vectors (about 1.3–1.6 µs per vector here). With
  18 patterns, EM converged in 15–17 iterations at both sizes. Real data with more distinct patterns will
  iterate over more patterns, so re-measure on your own vectors before quoting a number.
* **Scoring:** `score_many` materializes one `FSScore` per pair (about 860 bytes per pair at 100k,
  including per-field contributions). Use `iter_score` when the pairs do not need to be kept.
* **Sparse similarity:** TF-IDF cosine runs at about 160,000 pairs per second on sparse dict vectors. Soft
  TF-IDF does pairwise token comparisons (|S|·|T| inner similarities per direction) and runs at about
  14,000 pairs per second with Jaro–Winkler as the inner comparator.
* These figures are single-process measurements from this machine. They are not a throughput guarantee.
