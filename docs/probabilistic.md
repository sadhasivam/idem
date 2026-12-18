# Probabilistic linkage (IDEM 0.4)

This is the specification for the 0.4 surface: comparison levels, Fellegi–Sunter scoring, labelled and
EM estimation, term-frequency adjustment, TF-IDF and soft TF-IDF, two phonetic encoders, evaluation,
and the decision-to-resolution bridge. Decision record: `docs/adr/0009-probabilistic-linkage.md`.
Numbers quoted here come from the test suite, the optional differential checks and
`benchmarks/bench_probabilistic.py` (see `docs/benchmarks.md`).

## What a score means

| Score type | Produced by | Range | Meaning |
|---|---|---|---|
| `weighted_similarity` | `idem.matching.Matcher` (0.3) | [0, 1] | Weighted average of field similarities. **Not** a probability. |
| `fs_match_weight` | `FSScore.match_weight` | unbounded | Sum of log2 likelihood ratios (bits). **Never** a probability; no policy can be bound to it. |
| `fs_posterior_probability` | `FSScore.score` | [0, 1] | Posterior probability under the stated prior scope and parameters. Calibrated only as far as those were validated. |

A `DecisionPolicy` names its `score_type`; scores of another type, or from another configuration
fingerprint, are refused. Thresholds are caller policy, not defaults.

## Comparison levels and vectors (`idem.comparison`)

A `ComparisonSpec` lists ordered levels. For a field pair present on both sides, the **first** level
whose predicate holds wins; the last level is the fallback (`predicate=None`). A missing value on either
side gives the reserved level `missing`, which is never counted as disagreement.

```python
from idem.comparison import AtLeast, Comparator, ComparisonSpec, Exact, Level

name = ComparisonSpec(
    "name",
    (Level("exact", Exact()), Level("near", AtLeast(0.92)), Level("similar", AtLeast(0.82)), Level("other", None)),
    "similarity.jaro_winkler",
)
comparator = Comparator([name])
vector = comparator.compare_pair(left_record, right_record)   # ComparisonVector(levels=("near",), ...)
```

* Predicates: `Exact()` (preprocessed values equal; the algorithm is not run), `AtLeast(t)` (similarity ≥ t,
  0 < t ≤ 1), `Between(lower, upper)` (numeric output in `[lower, upper)`, e.g. a distance), and `Custom(name, f)`.
* Validation: thresholds must strictly decrease along the level order; level ids are unique and match
  `[a-z][a-z0-9_]*`; `missing` is reserved; `AtLeast` requires a similarity in [0, 1]; a fallback must be
  last. Algorithm output is checked at run time (finite; within [0, 1] for similarities).
* Fingerprint: `cmp1-…` over the declarative description (algorithm ids and versions, parameters, fields,
  preprocessing, predicates). Any change gives a new fingerprint.
* Vectors carry record keys, level ids and the fingerprint. Similarity values appear only with
  `include_similarity=True`, as evidence. Raw values never appear in a vector or its `repr`.
* Custom functions (`CustomFunction`, output `similarity` or `numeric`) and custom predicates are supported
  in memory. Serialized descriptions name them; loading requires the caller to supply them by name.

## Fellegi–Sunter model (`idem.probabilistic.FellegiSunterModel`)

For field `j` with observed level `l`:

```
m_jl = P(level l | match)        u_jl = P(level l | non-match)
w_j  = log2(m_jl / u_jl)         W = Σ_j w_j            (match weight, bits)
posterior log-odds (bits) = log2(p / (1 − p)) + W
posterior probability     = 1 / (1 + 2^−(posterior log-odds))   (computed stably in the log domain)
```

* `p` is the prior match probability for a **declared scope**: `prior_scope` is a required argument,
  `all_pairs` or `candidate_population`. A prior estimated from blocked candidates describes the blocked
  population and is labelled that way everywhere.
* Assumptions: conditional independence of fields given match status. Correlated fields (city and postal
  code, for example) inflate the evidence. The model does not check this.
* Missing values: `missing="neutral"` (default) contributes 0 and is excluded from the tables;
  `missing="modeled"` gives `missing` its own m and u. `min_compared_fields` (default 1) decides when the
  result is `INSUFFICIENT_EVIDENCE` instead of a score.
* Validation (no silent clipping): 0 < p < 1; every table covers exactly the expected levels; every
  probability is finite with 0 < x < 1; each table sums to 1 within 1e-9; the comparator matches.
* `FSScore` keeps the parts apart: `match_weight`, `prior_log2_odds`, `posterior_log2_odds`, `score`
  (posterior probability), and per-field `FSContribution`s (`baseline_bits`, `tf_bits`, `tf_status`,
  `total_bits`). `model.warnings` lists structural concerns (levels with m ≤ u, frequency reference
  mismatch).

### Artifacts

`to_dict()` / `to_json()` produce `idem.fellegi-sunter/1` JSON: the comparator description, parameter
tables, prior and scope, missing mode, training provenance (no record values), and an integrity
`fingerprint` (`fs1-…`). `from_dict()` rebuilds the comparator, re-binds custom items by name, recomputes
the fingerprint and refuses any mismatch. Nothing is imported, unpickled or executed. Frequency counts are
excluded unless `include_frequency_values=True`; the artifact keeps a summary digest, and loading requires
the caller to supply the table.

Known-answer test: the fingerprint of the reference model in `tests/unit/test_probabilistic_model.py`
is pinned, so any change to the serialization is caught.

## Estimation

### Labelled m/u (`fit_labeled`)

`m_jl = (c_jl^match + α) / (n_j^match + α·K_j)` and the same for `u` over non-matches, with pseudocount
`α > 0` and `K_j` table levels. Only labelled vectors are used. Unlabelled pairs are **excluded**, not
treated as non-matches, unless the caller declares `closed_world`. Warnings cover small label counts
(< 30 matches), zero support per field, and the closed-world assumption.

### Penalized EM (`fit_em`, `EMConfig`)

* **E-step:** responsibilities `r_i = P(match | levels_i)`, computed with log-sum-exp.
* **M-step:** responsibility-weighted counts with pseudocount `α`. This is the MAP update under a
  Dirichlet(α+1) prior on each level distribution. The **penalized objective**
  `LL + α·Σ_j Σ_k (log m_jk + log u_jk)` is non-decreasing (tested). The unpenalized log likelihood is
  reported alongside it.
* **Convergence:** `|Δ penalized objective| < tolerance`; `MAX_ITERATIONS` otherwise. Status values:
  `CONVERGED`, `MAX_ITERATIONS`, `CANCELLED`, `DEGENERATE`. A degenerate step (a probability or the prior
  leaves (0, 1)) stops the run and returns no model.
* **Speed:** vectors with identical level patterns are aggregated first. This is exact because both steps
  depend only on pattern counts, so iteration cost depends on the number of distinct patterns, not on N.
  Encoding each vector is still linear in N.
* **Starts:** start 0 uses the default tables (m decreasing and u increasing across the ordered levels) or
  explicit `initial` tables. Later starts perturb those by a SHA-256 counter-based draw seeded by `seed`.
  No global random state is used. The best penalized objective wins; every start is reported.
* **Label switching:** after convergence, if matches sit at worse (higher-index) levels on average, the
  components are swapped and the prior becomes `1 − p`. This is only done when the tables and the prior are
  free and the prior is estimated, because the prior belongs to the match component. Otherwise a warning
  says the components look reversed.
* **Fixed parameters:** `fixed` names comparisons and/or `"prior"`. Fixed fields keep their initial values;
  a warning says so when no explicit initial values were given.
* **Cancellation:** `should_stop` is polled before each iteration. A cancelled fit returns no model and
  keeps the history.
* **Bounds:** `max_iterations` ≤ 10 000, `starts` ≤ 20 (the Lab uses 300 and 5).

What EM does **not** do: use ground truth, guarantee a global maximum, or establish that the components are
matches and non-matches. Every result says so. Use held-out labels to check the fit (see Evaluation).

Population: a model fitted on candidate pairs carries the population fingerprint of those pairs.
`check_population(model, fingerprint)` warns when a different population is scored.

## Term-frequency adjustment (`TermFrequency`)

Applies only to an exact-agreement level, and only when attached explicitly. Reference frequencies come
from a declared population: `f_v = (c_v + s) / (N + s·K)` for observed `v` (smoothing `s > 0`; the observed
frequencies sum to 1), and `F = Σ_v f_v²`.

For exact agreement on `v`, the value-specific non-match agreement probability is `u_v = u_base · f_v² / F`.
Its weight is therefore

```
log2(m / u_v) = log2(m / u_base)  +  log2(F / f_v²)
                baseline           frequency adjustment (reported separately)
```

* The adjustment is never negative, because `F ≥ f_v²`. Rare values get the largest boost; the most common
  value gets the smallest. It is zero only when one value accounts for every agreement.
* `Σ_v (f_v²/F)·u_v = u_base`, so the baseline stays the average over agreeing values, and the adjustment
  only redistributes evidence across values. Frequency evidence is not added twice.
* Unseen values: `unseen="neutral"` (default) gives adjustment 0, with status `unseen_neutral`;
  `unseen="floor"` uses `f_u = s/(N + s·K)`, which gives the largest adjustment.
* The baseline `u_base` must be the agreement probability for any value in the non-match population. If it
  differs from `F` by more than 2× the model warns, because the reference population probably differs from
  the non-match population.
* Exports keep only the digest and summary by default (`include_frequency_values=True` adds the counts).

Adjusted scores are still not calibrated probabilities unless the baseline and the frequency reference
were validated together.

## TF-IDF and soft TF-IDF (`idem.similarity`)

**TF-IDF** (`TfidfModel`, model `tfidf1`): tokenizer `casefold-alnum-whitespace/1` (NFC, casefold;
punctuation, symbol, separator and control characters become spaces). Term frequency is the raw count
(`sublinear_tf=True` gives `1 + log(count)`). `idf(t) = log((1 + N) / (1 + df_t)) + 1`. Out-of-vocabulary
tokens use `df = 0` (`oov="max_idf"`, the default) or are dropped (`oov="ignore"`). Vectors are L2-normalized
sparse dicts; cosine is their dot product, so it is symmetric and in [0, 1]. An empty vector scores **0.0**
("no shared evidence"), deliberately unlike the 1.0 convention of other similarities. The fingerprint covers
the corpus statistics. Exports include the vocabulary only when asked.

**Soft TF-IDF** (`SoftTfidf`, `soft-tfidf1`): follows Cohen, Ravikumar & Fienberg (2003) with one deliberate
change. Alignment is **one-to-one** and greedy: pairs are taken in decreasing inner similarity (ties:
lexicographic), and each token is used at most once per direction. The reference definition lets several
tokens match one token; the sum can then exceed 1 (two identical tokens of weight 0.707 against one token of
weight 1 give 1.414). With one-to-one matching, Cauchy–Schwarz bounds the score by 1. The score is the
directional sum `Σ V_S(w)·V_T(v)·inner(w, v)`, symmetrized by averaging the two directions. Greedy
alignment is deterministic but not maximum-weight. The inner comparator is a registered token similarity
(default Jaro–Winkler); `inner ≥ threshold` is required for alignment.

## Phonetic encoders

* **NYSIIS** (`phonetic.nysiis`): original 1970 rules (start and end transcoding; vowels to A; K, Q, Z, M,
  PH and SCH translations; H and W dropped where they would repeat the previous key letter; trailing S, AY
  and A removed; six letters). Modified and "true" NYSIIS variants are not implemented. Y is not a vowel in
  this table, so `Smyth` gives `SNYT`.
* **Double Metaphone** (`phonetic.double_metaphone`): primary and alternate codes, truncation `max_length`
  (default 4, range 1–32). The alternate equals the primary when the word has no second pronunciation.
  Non-ASCII letters are ignored (never transliterated). Runs of other characters act as word separators,
  which the published space rules need (for example `JOSE` followed by a space).

Both are English-first heuristics (`languages=("en",)`). The rule sets include common German, Slavic,
Italian, French and Spanish name patterns, but coverage is partial. They are blocking and comparison signals,
not identifiers.

Validation. Known-answer vectors are in `tests/unit/test_phonetics_golden.py`. An optional differential test
in `tests/differential/` compares both encoders with the independent `abydos` package on generated names
(skipped unless it is installed). Results at the time of writing: NYSIIS agreed on all 622 test names (322
fixed names and 300 generated); Double Metaphone agreed on all 1,124 names (490 and 634 across two
corpora), after the convention that the reference leaves the alternate empty when it equals the primary.
Rule differences found during that work were corrected and are covered by the golden vectors: H and W
handling in NYSIIS; the Spanish `JOSE` rule and separator handling in Double Metaphone. The reference is GPLv3+ and is not a dependency, and no code or
outputs from it are stored in the repository.

## Evaluation (`idem.evaluation`)

* Labels: `LabelSet.of(positives, negatives=…)` or `closed_world=True`. A pair with no label is **unlabelled**
  and excluded from every metric. It is never a negative by default.
* Confusion metrics: precision, recall, specificity, false-positive rate, F1. A zero denominator gives `None`
  ("undefined"), never 0. `sweep()` gives a threshold table; abstentions (`None` scores) are never predicted
  positive.
* Curves: `roc_points`, `auc_roc` (trapezoid), `pr_points`, `average_precision` (step-wise). `None` when a
  class is absent.
* Calibration (probabilities only): `brier_score` (with the scored count), `reliability()` with equal-width
  bins (empty bins are `None`) and expected calibration error.
* Three recalls, reported separately by `recall_report`: **candidate recall** (labelled positives proposed by
  blocking), **conditional scoring recall** (accepted among those), and **end-to-end recall** (accepted among
  all labelled positives, so blocking misses count).
* Splits: `split_entity_disjoint(keys, positives, fractions, seed)` puts records linked by a labelled match
  on one side. Assignment is a seeded SHA-256 draw per group, so it does not depend on input order.
  `partition_pairs` drops pairs that cross splits and reports how many.

Evaluation on synthetic labels describes those datasets and that split only. It is not a production accuracy
claim.

## Decisions and resolution

* `DecisionPolicy(accept, review, reviewed_fingerprint=None, score_type="weighted_similarity")`. The default
  keeps 0.3 behaviour. `fs_posterior_probability` binds the policy to posterior scores; `fs_match_weight` is
  refused at construction.
* `decisions_to_edges(scored, policy, include_review=False)` returns `Edge`s for `ACCEPT` decisions (plus
  `REVIEW` when asked), the counts per decision, and how many review pairs were excluded. It refuses mixed
  score types or configurations. `Edge` stays in [0, 1], so log weights cannot reach resolution.
* `Resolver(...).resolve(nodes, edges)` is unchanged: must-link, cannot-link, the one-to-one bound and the
  component size limit all apply as before.

## Engines and extension points

* `idem.matching.engine.MatchingEngine` (protocol): `fingerprint` and `score(candidates, records)`. `Matcher`
  satisfies it. So does `idem.probabilistic.FellegiSunterEngine`, and so can any third-party object that
  returns scored pairs with `score`, `score_type`, `status` and `config_fingerprint`. Engines are injected as
  objects. IDEM never loads them by name.
* `ComparisonFunction` (protocol) and `CustomFunction`, `Custom` predicates: in-memory extension points.
  Serialized artifacts name them and require them on load.

## Validation summary

| Area | Evidence |
|---|---|
| FS arithmetic | Hand-computed weights and posteriors (`test_probabilistic_model.py`); extreme values; invalid inputs |
| Splink differential (optional) | 22 pairs on identical parameters (`tests/differential/test_fellegi_sunter_splink.py`): posterior log-odds agree to 1.8e-15 and posterior probabilities to 1.1e-16. Splink 5.0.0 (MIT) with DuckDB. Two both-sides-missing pairs are excluded because IDEM reports INSUFFICIENT_EVIDENCE where Splink returns the prior alone. Splink's `match_weight` already includes the prior. |
| EM | Parameter recovery on synthetic data; monotone penalized objective; permutation invariance; label-switch correction; fixed parameters; cancellation; degenerate inputs |
| Frequency | Hand-computed collision probability and adjustments; rare vs common; unseen policies; disabled equivalence |
| TF-IDF / soft TF-IDF | Formula checks; symmetry and range on random inputs; one-to-one inflation example |
| Phonetics | Known-answer vectors; optional differential corpus check (see above) |
| Evaluation | Hand-computed confusion matrices, ROC/AUC, AP, Brier, reliability, three recalls, splits |

## Limits and open items

* EM is unsupervised and can converge to local maxima; multi-start helps but does not prove a global
  optimum.
* Conditional independence is assumed; term-frequency adjustment and correlated fields interact in ways the
  library does not model.
* Calibration is measured only on the labelled data supplied. Nothing here is a trained production model.
* Not in 0.4: Splink, DuckDB or RapidFuzz adapters (optional extras; the native implementation is the
  reference); Bayesian linkage, logistic regression and decision trees; MinHash, SimHash, LSH and canopy
  blocking; Needleman–Wunsch and Smith–Waterman; Refined Soundex, Match Rating Approach, Daitch–Mokotoff and
  Cologne phonetics; weighted ratio; script-aware transliteration. `docs/roadmap-matrix.md` tracks each one.

## Migration notes (0.3 → 0.4)

* No public signature was removed. `DecisionPolicy` gained an optional `score_type` (default unchanged).
* `AlgorithmSpec.function` is optional, and `AlgorithmSpec.fitted` marks corpus-model metadata
  (`similarity.tfidf_cosine`, `similarity.soft_tfidf`). These are listed but cannot be created from the
  registry; create them through their model classes.
* New registered encoders: `phonetic.nysiis`, `phonetic.double_metaphone` (tuple output). The
  `PhoneticBlock` encoder set now includes `nysiis` and `double_metaphone` (primary code).
* `idem.web.adapters_linkage.run_resolution` accepts optional `edges`. The weighted path is unchanged.
* IDEM Lab: new routes (`/pipeline`, `/comparison`, `/model`, `/inspector`, `/evaluation`); the Resolution
  page offers a probability score source; the Similarity page has TF-IDF and soft TF-IDF panels.
