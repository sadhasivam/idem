# Algorithm specifications (registry)

Generated from `idem.algorithms` (idem 0.4.0). Every entry is implemented and tested. Entries marked *fitted* are metadata for corpus models you fit yourself (for example `idem.similarity.TfidfModel`) and cannot be created from the registry. Planned algorithms are listed in `docs/roadmap-matrix.md` and are not registered.

Conventions: Unicode code points (not graphemes); `None` inputs are rejected (callers choose a missing-value policy); similarities are in [0, 1] and are never match probabilities.

## Similarity (21)

### Exact — `similarity.exact` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `case_sensitive` (bool, default True) — Compare after casefold when False.
- **Notes:** 1.0 if equal else 0.0.

### Hamming similarity — `similarity.hamming` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** 1 - hamming / length; requires equal lengths.

### Levenshtein similarity — `similarity.levenshtein` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** 1 - distance / max(len).

### Damerau–Levenshtein similarity — `similarity.damerau_levenshtein` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** 1 - distance / max(len).

### Optimal string alignment similarity — `similarity.osa` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** 1 - distance / max(len).

### Jaro — `similarity.jaro` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **References:** M. A. Jaro, 1989
- **Notes:** Match window max(len)//2 - 1.

### Jaro–Winkler — `similarity.jaro_winkler` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `prefix_weight` (float, default 0.1, range 0.0..0.25) — Prefix scale p (p·max_prefix ≤ 1).; `max_prefix` (int, default 4, range 0..4) — Prefix length cap.; `boost_threshold` (float, default 0.7, range 0.0..1.0) — Boost only when Jaro exceeds this.
- **References:** W. E. Winkler, 1990
- **Notes:** Favours common prefixes. Boost applies only when Jaro > boost_threshold.

### Longest common subsequence — `similarity.lcs_subsequence` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** LCS length / max(len).

### Longest common substring — `similarity.lcs_substring` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Longest contiguous run / max(len).

### Ratcliff–Obershelp — `similarity.ratcliff_obershelp` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** False · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) typical, O(m²n) worst · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **References:** Ratcliff & Metzener, 1988
- **Notes:** Gestalt ratio 2M/T; matches difflib.SequenceMatcher(autojunk=False).ratio() in tests. Not symmetric in general (tie-breaking depends on argument order).

### Jaccard — `similarity.jaccard` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `multiset` (bool, default False) — Count repeated tokens (bag semantics) instead of sets.
- **Notes:** Unicode whitespace tokens (str.split)

### Sørensen–Dice — `similarity.sorensen_dice` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `multiset` (bool, default False) — Count repeated tokens (bag semantics) instead of sets.
- **Notes:** Unicode whitespace tokens (str.split)

### Overlap coefficient — `similarity.overlap` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Unicode whitespace tokens (str.split); set semantics.

### Cosine (token counts) — `similarity.cosine` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Unicode whitespace tokens (str.split); bag-of-words vectors.

### Tversky — `similarity.tversky` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** False · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `alpha` (float, default 0.5, range 0.0..10.0) — Weight of A − B.; `beta` (float, default 0.5, range 0.0..10.0) — Weight of B − A.
- **Notes:** Asymmetric unless alpha == beta.

### Token sort ratio — `similarity.token_sort_ratio` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** False · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Ratcliff–Obershelp of sorted tokens; no RapidFuzz equivalence claimed.

### Token set ratio — `similarity.token_set_ratio` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** False · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Max ratio over intersection/remainder constructions; no RapidFuzz equivalence claimed.

### Partial ratio — `similarity.partial_ratio` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** False · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(m·n²) worst; inputs ≤ 1000 code points · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Best window of the longer string; no RapidFuzz equivalence claimed.

### Character n-gram similarity — `similarity.ngram` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 1.0; one empty -> 0.0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `n` (int, default 2, range 1..5) — Gram length.; `pad` (bool, default True) — Pad with boundary markers.
- **Notes:** Sørensen–Dice over character n-gram multisets.

### Soft TF-IDF (one-to-one alignment) — `similarity.soft_tfidf` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** no tokens -> 0.0 (no shared evidence) · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(|S|·|T|) token comparisons per pair after fitting · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `threshold` (float, default 0.9, range 0.0..1.0) — Minimum inner token similarity to align.; `symmetric` (bool, default True) — Average the two directions (fit time).
- **References:** Cohen, Ravikumar & Fienberg, 2003 (one-to-one variant; see docstring)
- **Fitted model:** yes (metadata only; not executable from the registry)
- **Notes:** Fitted corpus model plus an inner token similarity: create it with idem.similarity.SoftTfidf(TfidfModel.fit(...)). Metadata only in the registry.

### TF-IDF cosine — `similarity.tfidf_cosine` v1.0.0

- **Input → output:** str, str → float (similarity ratio); range [0.0, 1.0]; higher_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** no tokens -> 0.0 (no shared evidence) · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) per string; fitting O(total tokens) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `sublinear_tf` (bool, default False) — Term frequency 1 + log(count) (fit time).; `oov` (enum, default 'max_idf') — Out-of-vocabulary tokens: max_idf (rare) or ignore (fit time).
- **References:** Salton & Buckley, 1988 (term weighting)
- **Fitted model:** yes (metadata only; not executable from the registry)
- **Notes:** Fitted corpus model: create it with idem.similarity.TfidfModel.fit(). Metadata only; it cannot be created from the registry.

## Distance (4)

### Hamming distance — `distance.hamming` v1.0.0

- **Input → output:** str, str → int (edits); range —; lower_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 0 · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Requires equal lengths (raises ValueError otherwise).

### Levenshtein distance — `distance.levenshtein` v1.0.0

- **Input → output:** str, str → int (edits); range —; lower_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 0; one empty -> length of the other · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) time, O(min(m,n)) memory · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `max_distance` (int, default None, range 0..None) — Early-exit cutoff; returns cutoff+1 when exceeded.
- **References:** V. I. Levenshtein, 1966

### Damerau–Levenshtein distance (unrestricted) — `distance.damerau_levenshtein` v1.0.0

- **Input → output:** str, str → int (edits); range —; lower_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 0; one empty -> length of the other · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) time and memory · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **References:** Lowrance & Wagner, 1975
- **Notes:** Transpositions of adjacent characters; substrings may be edited more than once.

### Optimal string alignment distance — `distance.osa` v1.0.0

- **Input → output:** str, str → int (edits); range —; lower_is_more_similar
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** both empty -> 0; one empty -> length of the other · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(mn) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Restricted Damerau–Levenshtein; not a metric.

## Phonetic (4)

### Soundex (American) — `phonetic.soundex` v1.0.0

- **Input → output:** str → str (4 chars) (code); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** en · **Unicode:** ASCII letters only; others ignored
- **Empty input:** no letters -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **References:** US National Archives Soundex

### Metaphone — `phonetic.metaphone` v1.0.0

- **Input → output:** str → str (code); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** en · **Unicode:** ASCII letters only; others ignored
- **Empty input:** no letters -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `max_length` (int, default None, range 1..32) — Truncate code (None = no limit).
- **References:** L. Philips, 1990

### NYSIIS (original rules) — `phonetic.nysiis` v1.0.0

- **Input → output:** str → str (≤ 6 chars) (code); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** en · **Unicode:** ASCII letters only; others ignored
- **Empty input:** no letters -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **References:** Taft, 1970 (NYSIIS, original rules)
- **Notes:** Original rules only; modified and 'true' NYSIIS variants are not implemented.

### Double Metaphone — `phonetic.double_metaphone` v1.0.0

- **Input → output:** str → tuple[str, str] (primary, alternate) (code); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** en · **Unicode:** ASCII letters only; other characters separate words
- **Empty input:** no letters -> ('', '') · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `max_length` (int, default 4, range 1..32) — Truncate each code (published default 4).
- **References:** Lawrence Philips, 2000 (Double Metaphone)
- **Notes:** English rules plus common German, Slavic, Italian, French and Spanish name patterns. Golden-tested against an independent implementation on 1,124 names (synthetic and common names). The alternate equals the primary when no second pronunciation exists.

## Text (9)

### Unicode NFC — `text.nfc` v1.0.0

- **Input → output:** str → str (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Lossless canonical composition.

### Unicode NFD — `text.nfd` v1.0.0

- **Input → output:** str → str (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Lossless canonical decomposition.

### Unicode NFKC — `text.nfkc` v1.0.0

- **Input → output:** str → str (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Lossy compatibility composition.

### Unicode NFKD — `text.nfkd` v1.0.0

- **Input → output:** str → str (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Lossy compatibility decomposition.

### Casefold — `text.casefold` v1.0.0

- **Input → output:** str → str (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Lossy full case folding.

### Collapse whitespace — `text.collapse_whitespace` v1.0.0

- **Input → output:** str → str (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Trim and collapse Unicode whitespace.

### Diacritic folding — `text.fold_diacritics` v1.0.0

- **Input → output:** str → str (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Lossy; removes combining marks (NFD/Mn).

### Whitespace tokenization — `text.tokenize_whitespace` v1.0.0

- **Input → output:** str → tuple[str, ...] (text); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> '' · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Notes:** Split on Unicode whitespace.

### Character n-grams — `text.char_ngrams` v1.0.0

- **Input → output:** str → tuple[str, ...] (n-grams); range —; not_applicable
- **Symmetric:** True · **Deterministic:** True · **Languages:** any · **Unicode:** code points
- **Empty input:** '' -> () · **Missing:** None is rejected (InputTypeError); callers decide missing-value policy
- **Complexity:** O(n) · **Backend:** python · **Dependencies:** none · **Suitable for identity/security:** False
- **Parameters:** `n` (int, default 2, range 1..10) — Gram length.; `pad` (bool, default True) — Pad with U+0002/U+0003 markers.

