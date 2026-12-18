"""Developer documentation shown on the IDEM Lab ``/docs`` page.

Sources, in order:

1. ``idem/web/_docs`` - the repository ``docs/`` folder bundled into the wheel at build time
   (see ``[tool.hatch.build.targets.wheel.force-include]``);
2. the repository ``docs/`` folder when running from a source checkout (editable install).

Only ``.md`` files from the index built here can be read, so arbitrary paths (``../x``) are
rejected. No UI imports; unit-tested directly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from urllib.parse import quote

GROUP_ORDER = ("Overview", "Decisions", "Specifications", "Planning", "Operations", "Other")
_GROUPS = {
    "architecture.md": "Overview",
    "web.md": "Overview",
    "token-spec.md": "Specifications",
    "algorithms.md": "Specifications",
    "probabilistic.md": "Specifications",
    "rules.md": "Specifications",
    "us-address-rules.md": "Specifications",
    "roadmap-matrix.md": "Planning",
    "backlog.md": "Planning",
    "traceability-v0.1.md": "Planning",
    "databricks.md": "Operations",
    "benchmarks.md": "Operations",
    "threat-model.md": "Operations",
}
DEFAULT_DOC = "architecture.md"
MAX_DOC_BYTES = 512_000
_LINK = re.compile(r"\]\(([^)\s#]+\.md)(#[^)\s]*)?\)")


@dataclass(frozen=True, slots=True)
class DocEntry:
    path: str  # POSIX path relative to the docs root, e.g. "adr/0005-opaque-token-design.md"
    title: str
    group: str


def _bundled() -> Traversable | None:
    root = files("idem.web").joinpath("_docs")
    return root if root.is_dir() else None


def _repository() -> Path | None:
    root = Path(__file__).resolve().parents[3] / "docs"
    return root if (root / DEFAULT_DOC).is_file() else None


def docs_root() -> tuple[Traversable | Path, str] | None:
    """The docs root and a human label for where it came from (``None`` if unavailable)."""
    bundled = _bundled()
    if bundled is not None:
        return bundled, "bundled with the installed package"
    repo = _repository()
    if repo is not None:
        return repo, "repository checkout (docs/)"
    return None


def _walk(node: Traversable | Path, prefix: str = "") -> list[tuple[str, Traversable | Path]]:
    out: list[tuple[str, Traversable | Path]] = []
    for child in sorted(node.iterdir(), key=lambda c: c.name):
        if child.name.startswith("."):
            continue
        if child.is_dir():
            out.extend(_walk(child, f"{prefix}{child.name}/"))
        elif child.name.endswith(".md"):
            out.append((f"{prefix}{child.name}", child))
    return out


def _title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].replace("`", "").strip()
    return fallback


def _group(path: str) -> str:
    if path.startswith("adr/"):
        return "Decisions"
    return _GROUPS.get(path, "Other")


def list_docs() -> list[DocEntry]:
    found = docs_root()
    if found is None:
        return []
    entries = []
    for path, node in _walk(found[0]):
        text = node.read_text(encoding="utf-8")
        entries.append(DocEntry(path, _title(text, path), _group(path)))
    order = {g: i for i, g in enumerate(GROUP_ORDER)}
    return sorted(entries, key=lambda e: (order[e.group], e.path != DEFAULT_DOC, e.path))


def read_doc(path: str) -> str:
    """Return a document's Markdown. Only indexed paths are allowed (no traversal)."""
    found = docs_root()
    if found is None:
        raise FileNotFoundError("documentation is not available in this installation")
    index = dict(_walk(found[0]))
    if path not in index:
        raise KeyError(f"unknown document {path!r}")
    text = index[path].read_text(encoding="utf-8")
    if len(text.encode("utf-8")) > MAX_DOC_BYTES:
        raise ValueError("document too large to display")
    return text


def _resolve(current: str, target: str) -> str:
    parts = [p for p in current.split("/")[:-1]]
    for piece in target.split("/"):
        if piece in ("", "."):
            continue
        if piece == "..":
            if parts:
                parts.pop()
            continue
        parts.append(piece)
    resolved = "/".join(parts)
    return resolved[5:] if resolved.startswith("docs/") else resolved


def rewrite_links(markdown: str, current: str, known: set[str]) -> str:
    """Point relative links to other docs at ``/docs?doc=...``; leave everything else unchanged."""

    def replace(match: re.Match[str]) -> str:
        target, anchor = match.group(1), match.group(2) or ""
        if "://" in target:
            return match.group(0)
        resolved = _resolve(current, target)
        if resolved not in known:
            return match.group(0)
        return f"](/docs?doc={quote(resolved)}{anchor})"

    return _LINK.sub(replace, markdown)
