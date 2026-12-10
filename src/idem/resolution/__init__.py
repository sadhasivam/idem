"""Resolution (roadmap 0.5 subset, delivered early): union-find, constrained and linkage
clustering, one-to-one assignment. Caller owns durable entity IDs and crosswalks."""

from idem.resolution.assignment import assign
from idem.resolution.resolver import (
    METHODS,
    Cluster,
    ConstraintConflict,
    Edge,
    RejectedEdge,
    Resolution,
    ResolutionPolicy,
    Resolver,
    edges_from_scores,
)
from idem.resolution.union_find import UnionFind, connected_components

__all__ = [
    "METHODS",
    "Cluster",
    "ConstraintConflict",
    "Edge",
    "RejectedEdge",
    "Resolution",
    "ResolutionPolicy",
    "Resolver",
    "UnionFind",
    "assign",
    "connected_components",
    "edges_from_scores",
]
