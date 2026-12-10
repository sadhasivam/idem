"""Packaging: the wheel ships every rule table, fixture, asset and bundled doc (and nothing else).

Builds a wheel from the source tree (no build isolation, so it works offline) and runs
tools/check_wheel.py on it, then proves the checker detects missing and unexpected files.
Skipped outside a source checkout (e.g. the clean installed-wheel environments).
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "check_wheel.py"
pytestmark = pytest.mark.skipif(
    not TOOL.exists()
    or not (ROOT / "src" / "idem").is_dir()
    or importlib.util.find_spec("build") is None
    or importlib.util.find_spec("hatchling") is None,
    reason="needs a source checkout with build + hatchling installed",
)


def _tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_wheel", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("wheel")
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(out)],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return next(out.glob("idem_er-*.whl"))


def _rewrite(src: Path, dst: Path, *, drop: str | None = None, add: str | None = None) -> Path:
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            if item.filename != drop:
                zout.writestr(item, zin.read(item.filename))
        if add:
            zout.writestr(add, b"x")
    return dst


def test_built_wheel_contains_all_resources(wheel: Path) -> None:
    tool = _tool()
    assert tool.check(wheel) == []
    names = set(zipfile.ZipFile(wheel).namelist())
    for required in (
        "idem/py.typed",
        "idem/address/providers/us/rules/manifest.json",
        "idem/address/providers/us/rules/street_suffixes.json",
        "idem/web/fixtures/linkage_truth.csv",
        "idem/web/assets/favicon.svg",
        "idem/web/_docs/architecture.md",
        "idem/web/_docs/adr/0008-idem-lab-web.md",
    ):
        assert required in names
    assert not any(n.startswith(("tests/", "media/")) or n.endswith(".png") for n in names)


def test_checker_detects_missing_and_unexpected_files(wheel: Path, tmp_path: Path) -> None:
    tool = _tool()
    table = "idem/address/providers/us/rules/states.json"
    missing = tool.check(_rewrite(wheel, tmp_path / "a.whl", drop=table))
    assert f"missing: {table}" in missing
    assert "rules manifest table not shipped: states.json" in missing
    extra = tool.check(_rewrite(wheel, tmp_path / "b.whl", add="idem/web/_docs/shot.png"))
    assert "unexpected: idem/web/_docs/shot.png" in extra
    assert "must not ship: idem/web/_docs/shot.png" in extra
    doc = "idem/web/_docs/token-spec.md"
    assert f"missing: {doc}" in tool.check(_rewrite(wheel, tmp_path / "c.whl", drop=doc))


def test_checker_rejects_core_runtime_dependency(wheel: Path, tmp_path: Path) -> None:
    tool = _tool()
    dst = tmp_path / "d.whl"
    with zipfile.ZipFile(wheel) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.endswith(".dist-info/METADATA"):
                data = data.replace(
                    b"Requires-Python", b"Requires-Dist: requests\nRequires-Python", 1
                )
            zout.writestr(item, data)
    assert "core runtime dependency: Requires-Dist: requests" in tool.check(dst)
