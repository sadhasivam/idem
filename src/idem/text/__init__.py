"""Country-neutral text primitives (0.1 text family; diacritic folding and n-grams added in 0.2).

All functions are pure and lossless unless documented otherwise. Compatibility
forms (NFKC/NFKD) and casefolding are lossy; IDEM never applies them to
canonical identity implicitly.
"""

from idem.text.normalize import (
    INVISIBLE_CHARACTERS,
    NGRAM_END,
    NGRAM_START,
    casefold,
    char_ngrams,
    collapse_whitespace,
    fold_diacritics,
    nfc,
    nfd,
    nfkc,
    nfkd,
    remove_invisible_characters,
    replace_control_characters,
    strip_characters,
    substitute_tokens,
    token_ngrams,
    tokenize_whitespace,
    unicode_normalize,
)

__all__ = [
    "INVISIBLE_CHARACTERS",
    "NGRAM_END",
    "NGRAM_START",
    "casefold",
    "char_ngrams",
    "collapse_whitespace",
    "fold_diacritics",
    "nfc",
    "nfd",
    "nfkc",
    "nfkd",
    "remove_invisible_characters",
    "replace_control_characters",
    "strip_characters",
    "substitute_tokens",
    "token_ngrams",
    "tokenize_whitespace",
    "unicode_normalize",
]
