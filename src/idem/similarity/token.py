"""Token- and n-gram-based similarities (0.2). All results are similarities in [0, 1].

Tokenization: Unicode whitespace (``str.split``); callers normalize case and
punctuation beforehand if wanted. Set semantics ignore repeated tokens;
multiset (bag) semantics count them. Two empty inputs -> 1.0; exactly one
empty -> 0.0.

The ``*_ratio`` functions use :func:`~idem.similarity.ratcliff_obershelp` on a
0..1 scale. They follow the widely used token-sort / token-set / partial-ratio
constructions, but IDEM makes **no claim of numerical equivalence** with
RapidFuzz or FuzzyWuzzy.
"""

from __future__ import annotations

import math
from collections import Counter

from idem.similarity._common import check_pair
from idem.similarity.character import ratcliff_obershelp
from idem.text.normalize import char_ngrams

#: Bound for :func:`partial_ratio` (O(m·n²) in the worst case).
PARTIAL_RATIO_MAX_LENGTH = 1_000


def _tokens(a: str, b: str) -> tuple[list[str], list[str]]:
    check_pair(a, b)
    return a.split(), b.split()


def _empty(ta: object, tb: object) -> float | None:
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.0
    return None


def jaccard(a: str, b: str, *, multiset: bool = False) -> float:
    """``|A∩B| / |A∪B|`` over whitespace tokens (multiset: sum of min / sum of max counts)."""
    ta, tb = _tokens(a, b)
    if (e := _empty(ta, tb)) is not None:
        return e
    if multiset:
        ca, cb = Counter(ta), Counter(tb)
        return sum((ca & cb).values()) / sum((ca | cb).values())
    sa, sb = set(ta), set(tb)
    return len(sa & sb) / len(sa | sb)


def sorensen_dice(a: str, b: str, *, multiset: bool = False) -> float:
    """``2|A∩B| / (|A| + |B|)`` over whitespace tokens."""
    ta, tb = _tokens(a, b)
    if (e := _empty(ta, tb)) is not None:
        return e
    if multiset:
        ca, cb = Counter(ta), Counter(tb)
        return 2 * sum((ca & cb).values()) / (len(ta) + len(tb))
    sa, sb = set(ta), set(tb)
    return 2 * len(sa & sb) / (len(sa) + len(sb))


def overlap_coefficient(a: str, b: str) -> float:
    """``|A∩B| / min(|A|, |B|)`` over token sets (Szymkiewicz-Simpson)."""
    ta, tb = _tokens(a, b)
    if (e := _empty(ta, tb)) is not None:
        return e
    sa, sb = set(ta), set(tb)
    return len(sa & sb) / min(len(sa), len(sb))


def cosine(a: str, b: str) -> float:
    """Cosine of token-count vectors (bag of words)."""
    ta, tb = _tokens(a, b)
    if (e := _empty(ta, tb)) is not None:
        return e
    ca, cb = Counter(ta), Counter(tb)
    dot = sum(ca[t] * cb[t] for t in ca.keys() & cb.keys())
    norm = math.sqrt(sum(v * v for v in ca.values())) * math.sqrt(sum(v * v for v in cb.values()))
    return dot / norm


def tversky(a: str, b: str, *, alpha: float = 0.5, beta: float = 0.5) -> float:
    """``|A∩B| / (|A∩B| + α|A−B| + β|B−A|)`` over token sets. **Asymmetric** unless α = β.

    α = β = 1 gives Jaccard; α = β = 0.5 gives Sørensen-Dice.
    """
    if alpha < 0 or beta < 0:
        raise ValueError("alpha and beta must be >= 0")
    ta, tb = _tokens(a, b)
    if (e := _empty(ta, tb)) is not None:
        return e
    sa, sb = set(ta), set(tb)
    common = len(sa & sb)
    denominator = common + alpha * len(sa - sb) + beta * len(sb - sa)
    return 0.0 if denominator == 0 else common / denominator


def token_sort_ratio(a: str, b: str) -> float:
    """Ratcliff-Obershelp ratio of the alphabetically sorted, space-joined tokens."""
    ta, tb = _tokens(a, b)
    return ratcliff_obershelp(" ".join(sorted(ta)), " ".join(sorted(tb)))


def token_set_ratio(a: str, b: str) -> float:
    """Max ratio over ``(I, I+A')``, ``(I, I+B')``, ``(I+A', I+B')`` where ``I`` is the sorted
    token intersection and ``A'``/``B'`` the sorted remainders (all space-joined)."""
    ta, tb = _tokens(a, b)
    if (e := _empty(ta, tb)) is not None:
        return e
    sa, sb = set(ta), set(tb)
    inter = " ".join(sorted(sa & sb))
    left = " ".join(x for x in (inter, " ".join(sorted(sa - sb))) if x)
    right = " ".join(x for x in (inter, " ".join(sorted(sb - sa))) if x)
    candidates = [ratcliff_obershelp(left, right)]
    if inter:
        candidates += [ratcliff_obershelp(inter, left), ratcliff_obershelp(inter, right)]
    return max(candidates)


def partial_ratio(a: str, b: str) -> float:
    """Best Ratcliff-Obershelp ratio between the shorter string and every equal-length
    window of the longer string (exhaustive). Inputs limited to 1000 code points."""
    check_pair(a, b, limit=PARTIAL_RATIO_MAX_LENGTH)
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if not short:
        return 1.0 if not long_ else 0.0
    best = 0.0
    width = len(short)
    for start in range(len(long_) - width + 1):
        best = max(best, ratcliff_obershelp(short, long_[start : start + width]))
        if best == 1.0:
            break
    return best


def ngram_similarity(a: str, b: str, *, n: int = 2, pad: bool = True) -> float:
    """Sørensen-Dice over character n-gram multisets (see :func:`idem.text.char_ngrams`)."""
    check_pair(a, b)
    ga, gb = Counter(char_ngrams(a, n, pad=pad)), Counter(char_ngrams(b, n, pad=pad))
    if not ga and not gb:
        return 1.0 if a == b else 0.0
    if not ga or not gb:
        return 0.0
    return 2 * sum((ga & gb).values()) / (sum(ga.values()) + sum(gb.values()))
