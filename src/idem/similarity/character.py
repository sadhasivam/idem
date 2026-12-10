"""Character-level distances and similarities (0.2).

All functions operate on Unicode code points (not grapheme clusters), are
deterministic and pure, and require ``str`` inputs. Distances: lower means more
similar. Similarities: in [0, 1], higher means more similar. Unless stated
otherwise, two empty strings have similarity 1.0 and distance 0, and an empty
versus a non-empty string has similarity 0.0.
"""

from __future__ import annotations

from collections import defaultdict

from idem.similarity._common import check_pair, normalized_similarity


def exact(a: str, b: str, *, case_sensitive: bool = True) -> float:
    """1.0 if equal (optionally after ``casefold``), else 0.0."""
    check_pair(a, b)
    if not case_sensitive:
        a, b = a.casefold(), b.casefold()
    return 1.0 if a == b else 0.0


def hamming(a: str, b: str) -> int:
    """Number of differing positions. Requires equal lengths (raises ``ValueError``)."""
    check_pair(a, b)
    if len(a) != len(b):
        raise ValueError("hamming distance requires strings of equal length")
    return sum(1 for x, y in zip(a, b, strict=True) if x != y)


def hamming_similarity(a: str, b: str) -> float:
    return normalized_similarity(hamming(a, b), a, b)


def levenshtein(a: str, b: str, *, max_distance: int | None = None) -> int:
    """Edit distance (insert, delete, substitute; each cost 1).

    Rolling-row dynamic programming, O(len(a)·len(b)) time, O(min) memory.
    With ``max_distance`` the computation stops early and returns
    ``max_distance + 1`` (sentinel) when the distance exceeds the cutoff.
    """
    check_pair(a, b)
    if max_distance is not None and (not isinstance(max_distance, int) or max_distance < 0):
        raise ValueError("max_distance must be a non-negative int")
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    if max_distance is not None and len(a) - len(b) > max_distance:
        return max_distance + 1
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i] + [0] * len(b)
        row_min = i
        for j, cb in enumerate(b, 1):
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb))
            current[j] = value
            row_min = min(row_min, value)
        if max_distance is not None and row_min > max_distance:
            return max_distance + 1
        previous = current
    distance = previous[-1]
    if max_distance is not None and distance > max_distance:
        return max_distance + 1
    return distance


def levenshtein_similarity(a: str, b: str) -> float:
    """``1 - levenshtein / max(len)``; both empty -> 1.0."""
    return normalized_similarity(levenshtein(a, b), a, b)


def osa_distance(a: str, b: str) -> int:
    """Optimal string alignment (restricted Damerau-Levenshtein).

    Adjacent transpositions cost 1, but no substring is edited more than once,
    so ``osa_distance("CA", "ABC") == 3``. Not a metric (triangle inequality fails).
    """
    check_pair(a, b)
    n, m = len(a), len(b)
    if n == 0 or m == 0:
        return max(n, m)
    two_back: list[int] = []
    previous = list(range(m + 1))
    for i in range(1, n + 1):
        current = [i] + [0] * m
        for j in range(1, m + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                value = min(value, two_back[j - 2] + 1)
            current[j] = value
        two_back, previous = previous, current
    return previous[m]


def osa_similarity(a: str, b: str) -> float:
    return normalized_similarity(osa_distance(a, b), a, b)


def damerau_levenshtein(a: str, b: str) -> int:
    """Unrestricted Damerau-Levenshtein distance (Lowrance-Wagner algorithm).

    Insertions, deletions, substitutions and transpositions of adjacent
    characters, with substrings editable more than once:
    ``damerau_levenshtein("CA", "ABC") == 2``. O(len(a)·len(b)) time and memory.
    """
    check_pair(a, b)
    n, m = len(a), len(b)
    if n == 0 or m == 0:
        return max(n, m)
    infinity = n + m
    last_row: dict[str, int] = defaultdict(int)
    table = [[0] * (m + 2) for _ in range(n + 2)]
    table[0][0] = infinity
    for i in range(n + 1):
        table[i + 1][0] = infinity
        table[i + 1][1] = i
    for j in range(m + 1):
        table[0][j + 1] = infinity
        table[1][j + 1] = j
    for i in range(1, n + 1):
        last_match_col = 0
        for j in range(1, m + 1):
            i1 = last_row[b[j - 1]]
            j1 = last_match_col
            if a[i - 1] == b[j - 1]:
                cost = 0
                last_match_col = j
            else:
                cost = 1
            table[i + 1][j + 1] = min(
                table[i][j] + cost,
                table[i + 1][j] + 1,
                table[i][j + 1] + 1,
                table[i1][j1] + (i - i1 - 1) + 1 + (j - j1 - 1),
            )
        last_row[a[i - 1]] = i
    return table[n + 1][m + 1]


def damerau_levenshtein_similarity(a: str, b: str) -> float:
    return normalized_similarity(damerau_levenshtein(a, b), a, b)


def jaro(a: str, b: str) -> float:
    """Jaro similarity. Match window ``max(len)//2 - 1`` (min 0); transpositions = half the
    out-of-order matched characters."""
    check_pair(a, b)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    window = max(max(len(a), len(b)) // 2 - 1, 0)
    a_flags = [False] * len(a)
    b_flags = [False] * len(b)
    matches = 0
    for i, ca in enumerate(a):
        for j in range(max(0, i - window), min(i + window + 1, len(b))):
            if not b_flags[j] and b[j] == ca:
                a_flags[i] = b_flags[j] = True
                matches += 1
                break
    if matches == 0:
        return 0.0
    half_transpositions = 0
    k = 0
    for i, ca in enumerate(a):
        if a_flags[i]:
            while not b_flags[k]:
                k += 1
            if ca != b[k]:
                half_transpositions += 1
            k += 1
    t = half_transpositions / 2
    return (matches / len(a) + matches / len(b) + (matches - t) / matches) / 3


def jaro_winkler(
    a: str, b: str, *, prefix_weight: float = 0.1, max_prefix: int = 4, boost_threshold: float = 0.7
) -> float:
    """Jaro-Winkler: ``j + l·p·(1 - j)`` when ``j > boost_threshold``.

    ``l`` = common prefix length capped at ``max_prefix``; ``p`` = ``prefix_weight``.
    Requires ``p·max_prefix <= 1`` so the result stays in [0, 1].
    """
    if not prefix_weight >= 0.0 or not isinstance(max_prefix, int) or max_prefix < 0:
        raise ValueError("prefix_weight must be >= 0 and max_prefix a non-negative int")
    if prefix_weight * max_prefix > 1.0:
        raise ValueError("prefix_weight * max_prefix must be <= 1")
    similarity = jaro(a, b)
    if similarity <= boost_threshold:
        return similarity
    prefix = 0
    for x, y in zip(a[:max_prefix], b[:max_prefix], strict=False):
        if x != y:
            break
        prefix += 1
    return similarity + prefix * prefix_weight * (1.0 - similarity)


def lcs_subsequence_length(a: str, b: str) -> int:
    """Length of the longest common subsequence (not necessarily contiguous)."""
    check_pair(a, b)
    if len(a) < len(b):
        a, b = b, a
    previous = [0] * (len(b) + 1)
    for ca in a:
        current = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            current[j] = previous[j - 1] + 1 if ca == cb else max(previous[j], current[j - 1])
        previous = current
    return previous[-1]


def lcs_subsequence_similarity(a: str, b: str) -> float:
    """``lcs_subsequence_length / max(len)``; both empty -> 1.0."""
    check_pair(a, b)
    longest = max(len(a), len(b))
    return 1.0 if longest == 0 else lcs_subsequence_length(a, b) / longest


def lcs_substring_length(a: str, b: str) -> int:
    """Length of the longest common contiguous substring."""
    check_pair(a, b)
    best = 0
    previous = [0] * (len(b) + 1)
    for ca in a:
        current = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                current[j] = previous[j - 1] + 1
                best = max(best, current[j])
        previous = current
    return best


def lcs_substring_similarity(a: str, b: str) -> float:
    """``lcs_substring_length / max(len)``; both empty -> 1.0."""
    check_pair(a, b)
    longest = max(len(a), len(b))
    return 1.0 if longest == 0 else lcs_substring_length(a, b) / longest


def _longest_match(
    a: str, b: str, positions: dict[str, list[int]], alo: int, ahi: int, blo: int, bhi: int
) -> tuple[int, int, int]:
    best_i, best_j, best_size = alo, blo, 0
    lengths: dict[int, int] = {}
    for i in range(alo, ahi):
        new_lengths: dict[int, int] = {}
        for j in positions.get(a[i], ()):
            if j < blo:
                continue
            if j >= bhi:
                break
            k = lengths.get(j - 1, 0) + 1
            new_lengths[j] = k
            if k > best_size:
                best_i, best_j, best_size = i - k + 1, j - k + 1, k
        lengths = new_lengths
    return best_i, best_j, best_size


def ratcliff_obershelp_matches(a: str, b: str) -> int:
    """Number of characters matched by the Ratcliff-Obershelp (gestalt) recursion.

    The longest common substring is chosen (earliest in ``a``, then earliest in
    ``b`` on ties) and the procedure recurses on the unmatched left and right
    regions. Same tie-breaking as ``difflib.SequenceMatcher`` without junk.
    """
    check_pair(a, b)
    positions: dict[str, list[int]] = defaultdict(list)
    for j, ch in enumerate(b):
        positions[ch].append(j)
    total = 0
    queue = [(0, len(a), 0, len(b))]
    while queue:
        alo, ahi, blo, bhi = queue.pop()
        i, j, k = _longest_match(a, b, positions, alo, ahi, blo, bhi)
        if k:
            total += k
            if alo < i and blo < j:
                queue.append((alo, i, blo, j))
            if i + k < ahi and j + k < bhi:
                queue.append((i + k, ahi, j + k, bhi))
    return total


def ratcliff_obershelp(a: str, b: str) -> float:
    """Gestalt pattern matching ratio ``2·M / (len(a) + len(b))``; both empty -> 1.0."""
    check_pair(a, b)
    total = len(a) + len(b)
    return 1.0 if total == 0 else 2.0 * ratcliff_obershelp_matches(a, b) / total
