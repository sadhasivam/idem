"""Hungarian (Kuhn-Munkres) assignment with forbidden edges and optional non-assignment.

``assign(weights)`` maximizes the total weight of a one-to-one assignment between rows
and columns. ``None`` entries are forbidden. Every row and column may stay unassigned
(the matrix is augmented with zero-cost dummies), so forbidden or negative-weight
edges are never forced. O((R+C)³). Deterministic for a given matrix.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from idem.errors import ConfigurationError


def _hungarian_min(cost: list[list[float]]) -> list[int]:
    """Square minimum-cost assignment; returns column index for each row."""
    n = len(cost)
    inf = math.inf
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [inf] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = inf
            j1 = 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    result = [0] * n
    for j in range(1, n + 1):
        if p[j]:
            result[p[j] - 1] = j - 1
    return result


def assign(
    weights: Sequence[Sequence[float | None]], *, max_size: int = 400
) -> list[tuple[int, int, float]]:
    """Maximum-weight one-to-one assignment. Returns ``(row, col, weight)`` sorted by row."""
    rows = len(weights)
    cols = len(weights[0]) if rows else 0
    if any(len(r) != cols for r in weights):
        raise ConfigurationError("weights must be a rectangular matrix")
    if rows + cols > max_size:
        raise ConfigurationError(f"assignment limited to rows + cols <= {max_size}")
    if rows == 0 or cols == 0:
        return []
    finite = [abs(w) for r in weights for w in r if w is not None]
    if any(not math.isfinite(w) for w in finite):
        raise ConfigurationError("weights must be finite")
    big = 1.0 + 2.0 * (sum(finite) + 1.0) * (rows + cols)
    n = rows + cols
    cost = [[0.0] * n for _ in range(n)]
    for i in range(rows):
        for j in range(cols):
            w = weights[i][j]
            cost[i][j] = big if w is None else -float(w)
    result = []
    for i, j in enumerate(_hungarian_min(cost)[:rows]):
        if j < cols and weights[i][j] is not None and cost[i][j] < 0:
            w = weights[i][j]
            assert w is not None
            result.append((i, j, float(w)))
    return result
