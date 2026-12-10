"""Run every example script as a subprocess (offline, synthetic data)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SCRIPTS = sorted(p for p in EXAMPLES.glob("*.py") if not p.name.startswith("_"))
KEY_HEX = bytes(range(32)).hex()


@pytest.mark.skipif(not EXAMPLES.is_dir(), reason="examples not shipped")
@pytest.mark.parametrize("script", SCRIPTS, ids=[p.stem for p in SCRIPTS])
def test_example_runs(script: Path) -> None:
    env = {**os.environ, "IDEM_EXAMPLE_KEY_HEX": KEY_HEX}
    proc = subprocess.run(  # noqa: S603
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip()


def test_address_example_output() -> None:
    proc = subprocess.run(  # noqa: S603
        [sys.executable, str(EXAMPLES / "address_standalone.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "123 N MAIN ST APT 4B; PHILADELPHIA; PA; 19103" in proc.stdout
    assert "verification: NOT_PERFORMED" in proc.stdout
