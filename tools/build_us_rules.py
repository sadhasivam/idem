"""Regenerate the bundled US rule tables from saved USPS Publication 28 pages.

Development-only tool; never imported by the SDK and never run at runtime.

Usage (pages downloaded manually from https://pe.usps.com/text/pub28/ into an
isolated directory; pass the directory and output directory as arguments)::

    python -I tools/build_us_rules.py <download_dir> src/idem/address/providers/us/rules

Expected input files: 28apb.htm (Appendix B), 28apc_002.htm (Appendix C1),
28apc_003.htm (Appendix C2).
"""

from __future__ import annotations

import json
import sys
from html.parser import HTMLParser
from pathlib import Path

SOURCE = "USPS Publication 28 - Postal Addressing Standards, October 2024 (PSN 7610-03-000-3688)"


class _TableRows(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _rows(path: Path) -> list[list[str]]:
    parser = _TableRows()
    parser.feed(path.read_text(encoding="utf-8", errors="strict"))
    return [r for r in parser.rows if any(c for c in r)]


def _upper(text: str) -> str:
    return " ".join(text.upper().split())


def build_states(path: Path) -> dict[str, object]:
    territories = {"AS", "GU", "MP", "PR", "VI"}
    freely_associated = {"FM", "MH", "PW"}
    entries = []
    section = None
    for row in _rows(path):
        if len(row) < 2:
            continue
        name, code = row[0], row[1]
        if code == "Abbreviation":
            section = name
            continue
        if section == "State/Possession":
            if code == "DC":
                category = "federal_district"
            elif code in territories:
                category = "territory"
            elif code in freely_associated:
                category = "freely_associated_state"
            else:
                category = "state"
        elif section and section.startswith("Military"):
            category = "military"
        else:
            continue
        entries.append(
            {
                "code": code,
                "name": _upper(name.replace("Americas(", "Americas (")),
                "category": category,
            }
        )
    codes = [e["code"] for e in entries]
    assert len(codes) == len(set(codes)) == 62, len(codes)
    return {"source": SOURCE + ", Appendix B", "entries": sorted(entries, key=lambda e: e["code"])}


def build_directionals(path: Path) -> dict[str, object]:
    entries = []
    section = None
    for row in _rows(path):
        if len(row) >= 2 and row[1] == "Abbreviation":
            section = row[0]
            continue
        if section == "Geographic Directional" and len(row) >= 2:
            entries.append({"name": _upper(row[0]), "abbreviation": row[1]})
    assert len(entries) == 8, entries
    return {"source": SOURCE + ", Appendix B (Geographic Directional)", "entries": entries}


def build_suffixes(path: Path) -> dict[str, object]:
    groups: list[dict[str, object]] = []
    for row in _rows(path)[1:]:
        cells = [c for c in row if c]
        if len(cells) == 3:
            groups.append({"primary": cells[0], "standard": cells[2], "variants": {cells[1]}})
        elif len(cells) == 1 and groups and cells[0].isupper() and " " not in cells[0]:
            variants = groups[-1]["variants"]
            assert isinstance(variants, set)
            variants.add(cells[0])
        else:
            raise ValueError(f"unexpected C1 row: {row!r}")
    standards = {str(g["standard"]) for g in groups}
    out = []
    resolved: list[dict[str, str]] = []
    variant_owner: dict[str, str] = {}
    for g in groups:
        variants = g["variants"]
        assert isinstance(variants, set)
        variants.update({str(g["primary"]), str(g["standard"])})
        for v in sorted(variants):
            if v in standards and v != g["standard"]:
                # A published standard abbreviation always maps to itself so that
                # standardization is idempotent (e.g. MDW is the standard for MEADOW
                # and also listed as a common form of MEADOWS).
                variants.discard(v)
                resolved.append(
                    {"variant": v, "listed_under": str(g["standard"]), "resolved_to": v}
                )
                continue
            if v in variant_owner and variant_owner[v] != g["standard"]:
                raise ValueError(f"variant {v} maps to two standards")
            variant_owner[v] = str(g["standard"])
        out.append(
            {"primary": g["primary"], "standard": g["standard"], "variants": sorted(variants)}
        )
    return {"source": SOURCE + ", Appendix C1", "conflicts_resolved": resolved, "entries": out}


def build_units(path: Path) -> dict[str, object]:
    entries = []
    for row in _rows(path)[1:]:
        if len(row) < 2 or row[0].startswith("*") or row[0].startswith("Blank"):
            continue
        abbr = row[1]
        requires_range = not abbr.endswith("**")
        abbr = abbr.rstrip("*")
        entries.append(
            {"name": _upper(row[0]), "abbreviation": abbr, "requires_identifier": requires_range}
        )
    assert len(entries) == 24, len(entries)
    return {
        "source": SOURCE + ", Appendix C2",
        "note": "Names are reproduced as published (e.g. 'HANGER'). '#' is handled separately by the parser.",
        "entries": entries,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    src, dst = Path(argv[1]), Path(argv[2])
    tables = {
        "states.json": build_states(src / "28apb.htm"),
        "directionals.json": build_directionals(src / "28apb.htm"),
        "street_suffixes.json": build_suffixes(src / "28apc_002.htm"),
        "unit_designators.json": build_units(src / "28apc_003.htm"),
    }
    for name, data in tables.items():
        (dst / name).write_text(
            json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(name, len(data["entries"]))  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
