# ADR-0009: Probabilistic linkage contracts (0.4)

* Status: Accepted (2026-12-16). Delivered in idem 0.4.0 (P0 complete; P1 items as listed in
  `docs/roadmap-matrix.md`).

## Context
0.3 scores pairs with a weighted similarity in [0, 1] and decides with thresholds the caller
chose. That score is neither a match weight nor a probability. 0.4 adds a Fellegi–Sunter
model, estimation (labelled and EM), frequency-aware evidence and evaluation. Each of those
creates a way to present a number as a probability when it is not one.

## Decisions
1. **Score types are distinct and named.** `weighted_similarity` (0.3), `fs_match_weight`
   (sum of log2 likelihood ratios, unbounded), `fs_posterior_probability` (a probability,
   computed from prior odds plus weight). Every scored result carries `score_type`,
   `model_version` and `config_fingerprint`. A `DecisionPolicy` names the score type it
   applies to and refuses results of any other type or fingerprint. A policy on
   `fs_match_weight` cannot be constructed, so a probability threshold is never applied to a
   log weight.
2. **Comparison levels are categorical evidence.** A `ComparisonSpec` is an ordered list of
   levels: the first predicate that holds wins, the last level is an exhaustive fallback, and
   missing values map to the reserved `missing` level. Missing is never disagreement.
   Predicates are declarative (exact, at-least similarity, numeric range) or a named custom
   predicate. Similarity thresholds must strictly decrease along the level order.
3. **Model artifacts are data, not code.** `FellegiSunterModel` round-trips through JSON with
   a schema version and an integrity fingerprint (`fs1-…`). Custom functions and predicates are
   re-bound by name from caller-supplied mappings on load; nothing is imported or unpickled.
   Frequency tables are not exported by default: the artifact keeps a summary digest, and the
   caller supplies the table on load.
4. **Priors are scoped.** `prior_scope` is a required argument: `all_pairs` or
   `candidate_population`. A prior estimated from blocked candidates is conditional on the
   blocking and is labelled as such. Scoring a population different from the training
   population raises a warning.
5. **EM is a penalized (MAP) EM.** The M-step uses pseudocount smoothing `α`, which is MAP
   under a Dirichlet(α+1) prior on each level distribution. The reported penalized objective
   is non-decreasing across iterations (tested). The unpenalized log likelihood is reported
   alongside it. Multi-start uses a seeded, non-cryptographic RNG for perturbations only.
   Components are oriented after fitting so that matches are the component with better
   (lower-index) levels; a flip is reported.
6. **Frequency adjustment is a documented probabilistic formulation.** For exact agreement on
   value `v`, `u_v = u_base · f_v² / F` where `f_v` is the smoothed reference frequency and
   `F = Σ f_w²`. The adjustment in bits is `log2(F / f_v²)`, reported separately from the
   baseline `log2(m / u_base)`. `u_base` is preserved as the average over agreeing values, so
   frequency evidence is not added twice. Unseen values default to a neutral adjustment.
7. **Resolution accepts only probabilities.** `decisions_to_edges` builds `Edge`s from
   `ACCEPT` decisions (optionally `REVIEW`) and refuses any score type outside `[0, 1]`
   probabilities or weighted similarities, and any mix of score types or fingerprints.
8. **Evaluation is explicit about labels.** Labels are positive pairs plus either explicit
   negatives or a declared closed world. Unlabelled pairs are excluded from metrics and
   counted. Recall is reported three ways: blocking (candidate) recall, conditional scoring
   recall on candidates, and end-to-end recall including pairs blocking never proposed.
   Undefined metrics are `None`, never zero.

## Consequences
* Learned values are only as good as their labels, population and blocking. The docs and the
  Lab say so next to every probability.
* Calibration is measured on held-out labelled data (Brier score and reliability bins), not
  assumed. Synthetic results do not predict production accuracy.
* Splink, DuckDB and RapidFuzz remain optional. The native implementation is the reference;
  any differential test is a development-only check, pinned and documented.
