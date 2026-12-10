from __future__ import annotations

from pathlib import Path

import pytest

from idem.evidence import RULES

DOC = Path(__file__).resolve().parents[2] / "docs" / "rules.md"


@pytest.mark.skipif(not DOC.is_file(), reason="docs not available")
def test_rule_catalog_documented() -> None:
    text = DOC.read_text(encoding="utf-8")
    for rule_id, spec in RULES.items():
        assert f"| `{rule_id}` | {spec.severity.value} |" in text
