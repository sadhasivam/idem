"""Direct comparison functions (0.2). Distances: lower = more similar; similarities in [0, 1].

A similarity score is **not** a match probability and never implies an entity decision.
Use :mod:`idem.algorithms` for metadata, discovery and configured instances.
"""

from idem.similarity.character import (
    damerau_levenshtein,
    damerau_levenshtein_similarity,
    exact,
    hamming,
    hamming_similarity,
    jaro,
    jaro_winkler,
    lcs_subsequence_length,
    lcs_subsequence_similarity,
    lcs_substring_length,
    lcs_substring_similarity,
    levenshtein,
    levenshtein_similarity,
    osa_distance,
    osa_similarity,
    ratcliff_obershelp,
)
from idem.similarity.tfidf import TfidfModel, tokenize
from idem.similarity.token import (
    cosine,
    jaccard,
    ngram_similarity,
    overlap_coefficient,
    partial_ratio,
    sorensen_dice,
    token_set_ratio,
    token_sort_ratio,
    tversky,
)

__all__ = [
    "TfidfModel",
    "cosine",
    "damerau_levenshtein",
    "damerau_levenshtein_similarity",
    "exact",
    "hamming",
    "hamming_similarity",
    "jaccard",
    "jaro",
    "jaro_winkler",
    "lcs_subsequence_length",
    "lcs_subsequence_similarity",
    "lcs_substring_length",
    "lcs_substring_similarity",
    "levenshtein",
    "levenshtein_similarity",
    "ngram_similarity",
    "osa_distance",
    "osa_similarity",
    "overlap_coefficient",
    "partial_ratio",
    "ratcliff_obershelp",
    "sorensen_dice",
    "token_set_ratio",
    "token_sort_ratio",
    "tokenize",
    "tversky",
]
