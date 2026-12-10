"""Deterministic disjoint-set (union-find) with path compression.

The root of every set is its smallest element, so output does not depend on
union order. By default ``find`` adds unknown items as singletons; with ``strict=True``
the universe is fixed at construction and unknown items raise ``KeyError`` (the message
does not include the item).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Iterable
from typing import Any, Generic, Protocol, TypeVar


class _Orderable(Hashable, Protocol):
    def __lt__(self, other: Any, /) -> bool: ...


T = TypeVar("T", bound=_Orderable)


class UnionFind(Generic[T]):
    def __init__(self, items: Iterable[T] = (), *, strict: bool = False) -> None:
        self._parent: dict[T, T] = {}
        for item in items:
            self._parent.setdefault(item, item)
        self._strict = strict

    def __len__(self) -> int:
        return len(self._parent)

    def __contains__(self, item: object) -> bool:
        return item in self._parent

    def add(self, item: T) -> None:
        if self._strict and item not in self._parent:
            raise KeyError("strict UnionFind: cannot add items after construction")
        self._parent.setdefault(item, item)

    def find(self, item: T) -> T:
        if item not in self._parent:
            if self._strict:
                raise KeyError("strict UnionFind: item is not in the universe")
            self._parent[item] = item
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != root:
            self._parent[item], item = root, self._parent[item]
        return root

    def union(self, a: T, b: T) -> T:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return ra
        low, high = (ra, rb) if ra < rb else (rb, ra)
        self._parent[high] = low
        return low

    def connected(self, a: T, b: T) -> bool:
        return self.find(a) == self.find(b)

    def groups(self) -> list[list[T]]:
        """Groups sorted internally and by their smallest member."""
        table: dict[T, list[T]] = defaultdict(list)
        for item in self._parent:
            table[self.find(item)].append(item)
        return sorted((sorted(g) for g in table.values()), key=lambda g: g[0])


def connected_components(nodes: Iterable[T], edges: Iterable[tuple[T, T]]) -> list[list[T]]:
    uf: UnionFind[T] = UnionFind(nodes)
    for a, b in edges:
        uf.union(a, b)
    return uf.groups()
