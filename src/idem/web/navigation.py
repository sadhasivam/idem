"""Navigation model and capability-to-screen status matrix."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Status = Literal["implemented", "planned"]


@dataclass(frozen=True, slots=True)
class NavItem:
    key: str
    label: str
    path: str
    group: str
    status: Status
    purpose: str
    #: SDK release that provides the capability behind this screen.
    sdk_release: str
    sdk_api: str


NAV: tuple[NavItem, ...] = (
    NavItem(
        "overview",
        "Overview",
        "/",
        "Workbench",
        "implemented",
        "Capability readiness and in-session activity.",
        "0.1",
        "idem.__version__, ProviderRegistry",
    ),
    NavItem(
        "text",
        "Text",
        "/text",
        "Preparation",
        "implemented",
        "Apply ordered text transformations and inspect every stage.",
        "0.1",
        "idem.text",
    ),
    NavItem(
        "address",
        "Address",
        "/address",
        "Preparation",
        "implemented",
        "Sanitize, normalize, standardize and structurally validate addresses.",
        "0.1",
        "idem.AddressProcessor",
    ),
    NavItem(
        "organization",
        "Organization",
        "/organization",
        "Preparation",
        "implemented",
        "Conservative organization-name normalization with evidence.",
        "0.1",
        "idem.organization.normalize_organization_name",
    ),
    NavItem(
        "canonicalization",
        "Canonicalization",
        "/canonicalization",
        "Preparation",
        "implemented",
        "Inspect SDK canonical token payloads and compare two inputs byte by byte.",
        "0.1",
        "idem.identity.*_payload",
    ),
    NavItem(
        "opaque",
        "Opaque ID",
        "/opaque-id",
        "Identity",
        "implemented",
        "Generate 12-character keyed tokens with a session-only synthetic key.",
        "0.1",
        "idem.Tokenizer",
    ),
    NavItem(
        "similarity",
        "Similarity",
        "/similarity",
        "Algorithms",
        "implemented",
        "Compare algorithms against identical inputs.",
        "0.2",
        "idem.algorithms, idem.similarity",
    ),
    NavItem(
        "phonetics",
        "Phonetics",
        "/phonetics",
        "Algorithms",
        "implemented",
        "Encode names phonetically and compare codes.",
        "0.2",
        "idem.phonetics",
    ),
    NavItem(
        "catalog",
        "Catalog",
        "/catalog",
        "Algorithms",
        "implemented",
        "Registry metadata for implemented algorithms and the planned catalog.",
        "0.2",
        "idem.algorithms",
    ),
    NavItem(
        "blocking",
        "Blocking",
        "/blocking",
        "Linkage",
        "implemented",
        "Generate candidate pairs with blocking rules and inspect reduction.",
        "0.3",
        "idem.blocking",
    ),
    NavItem(
        "matching",
        "Matching",
        "/matching",
        "Linkage",
        "implemented",
        "Score candidate pairs with configured comparisons and decision bands.",
        "0.3",
        "idem.matching, idem.evaluation",
    ),
    NavItem(
        "resolution",
        "Resolution",
        "/resolution",
        "Linkage",
        "implemented",
        "Cluster scored pairs under an explicit policy and explore the graph.",
        "0.5 (subset)",
        "idem.resolution",
    ),
    NavItem(
        "benchmarks",
        "Benchmarks",
        "/benchmarks",
        "Engineering",
        "implemented",
        "Measure throughput and latency of implemented SDK operations.",
        "0.1",
        "public SDK API (thin runner)",
    ),
    NavItem(
        "docs",
        "Docs",
        "/docs",
        "Reference",
        "implemented",
        "Architecture, decisions, specifications and roadmap (developer docs).",
        "—",
        "docs/ (bundled)",
    ),
)

BY_KEY = {item.key: item for item in NAV}
GROUPS = tuple(dict.fromkeys(item.group for item in NAV))
