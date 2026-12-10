"""Package resources are importable from wherever idem is installed (source tree or wheel).

Runs in the clean installed-wheel environments too, where it checks the *installed* package.
"""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path

import pytest

from idem.address.providers.us.rules import load_rules

PKG = files("idem")


def test_py_typed_and_rule_tables_present() -> None:
    assert PKG.joinpath("py.typed").is_file()
    rules = PKG.joinpath("address/providers/us/rules")
    manifest = json.loads(rules.joinpath("manifest.json").read_text("utf-8"))
    for table in manifest["tables"]:
        assert rules.joinpath(table).is_file(), table
    loaded = load_rules()
    assert loaded.rules_version == manifest["rules_version"]
    assert loaded.suffixes and loaded.units and loaded.directionals


def test_lab_fixtures_and_assets_present() -> None:
    web = PKG.joinpath("web")
    for name in ("examples.json", "linkage_left.csv", "linkage_right.csv", "linkage_truth.csv"):
        assert web.joinpath("fixtures", name).is_file(), name
    assert web.joinpath("assets", "favicon.svg").is_file()


def test_bundled_docs_match_repository_docs() -> None:
    bundled = PKG.joinpath("web", "_docs")
    installed = "site-packages" in str(PKG)
    if not bundled.is_dir():
        if installed:
            pytest.fail("installed wheel is missing bundled docs (idem/web/_docs)")
        pytest.skip("source checkout: docs are read from docs/ directly")
    names = sorted(
        str(Path(str(p)).relative_to(str(bundled))) for p in Path(str(bundled)).rglob("*.md")
    )
    assert "architecture.md" in names
    repo_docs = Path.cwd() / "docs"
    if repo_docs.is_dir():
        expected = sorted(str(p.relative_to(repo_docs)) for p in repo_docs.rglob("*.md"))
        assert names == expected
