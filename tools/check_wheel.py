"""Verify a built wheel ships every package resource and nothing it should not (development tool).

    python tools/check_wheel.py dist/idem_er-*.whl

Expected contents are derived from the source tree, so a new rule table, fixture or doc is
covered automatically:

* every file under ``src/idem`` (modules, ``py.typed``, rule tables, Lab fixtures and assets),
  excluding caches;
* every ``docs/**/*.md`` as ``idem/web/_docs/...`` (IDEM Lab /docs page);
* every table named in the US rules ``manifest.json``, byte-identical to the source;
* the core has no unconditional dependency (``Requires-Dist`` only behind an ``extra``).

Fails if anything is missing, differs, or is unexpected (tests, media/screenshots, images in
docs, bytecode, files outside ``idem/`` and the dist-info).
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "idem"
DOCS = ROOT / "docs"
RULES = SRC / "address" / "providers" / "us" / "rules"


def expected_files() -> dict[str, Path]:
    out: dict[str, Path] = {}
    for path in SRC.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            out["idem/" + path.relative_to(SRC).as_posix()] = path
    for path in DOCS.rglob("*.md"):
        out["idem/web/_docs/" + path.relative_to(DOCS).as_posix()] = path
    return out


def check(wheel: Path) -> list[str]:
    problems: list[str] = []
    with zipfile.ZipFile(wheel) as zf:
        names = {n for n in zf.namelist() if not n.endswith("/")}
        expected = expected_files()
        for name, source in sorted(expected.items()):
            if name not in names:
                problems.append(f"missing: {name}")
            elif zf.read(name) != source.read_bytes():
                problems.append(f"differs from source: {name}")
        dist_info = {n for n in names if n.split("/")[0].endswith(".dist-info")}
        for name in sorted(names - set(expected) - dist_info):
            problems.append(f"unexpected: {name}")
        for name in sorted(names):
            low = name.lower()
            if low.endswith((".pyc", ".png", ".jpg", ".jpeg", ".gif")) or "/tests/" in low:
                problems.append(f"must not ship: {name}")
        manifest = json.loads((RULES / "manifest.json").read_text("utf-8"))
        for table in manifest["tables"]:
            if f"idem/address/providers/us/rules/{table}" not in names:
                problems.append(f"rules manifest table not shipped: {table}")
        metadata = next((n for n in dist_info if n.endswith("/METADATA")), None)
        if metadata is None:
            problems.append("no METADATA in dist-info")
        else:
            for line in zf.read(metadata).decode("utf-8").splitlines():
                if line.startswith("Requires-Dist:") and "extra ==" not in line:
                    problems.append(f"core runtime dependency: {line}")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    wheel = Path(argv[0])
    problems = check(wheel)
    expected = expected_files()
    docs = sum(1 for n in expected if n.startswith("idem/web/_docs/"))
    data = sum(1 for n in expected if not n.endswith(".py") and not n.startswith("idem/web/_docs/"))
    if problems:
        print(f"{wheel.name}: {len(problems)} problem(s)")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(
        f"{wheel.name}: OK - {len(expected)} expected files present and byte-identical "
        f"({data} data files incl. rules/fixtures/assets, {docs} bundled docs); no extras shipped"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
