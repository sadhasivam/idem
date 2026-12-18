"""The probabilistic example is deterministic: identical output on every run (seeded data,
seeded multi-start, hash-based draws, sorted outputs)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "probabilistic_linkage.py"


def _run() -> str:
    proc = subprocess.run(  # noqa: S603
        [sys.executable, str(EXAMPLE)],
        capture_output=True,
        text=True,
        env={**os.environ},
        timeout=120,
        check=True,
    )
    return proc.stdout


def test_example_output_is_reproducible_and_states_its_scope() -> None:
    first = _run()
    assert first == _run()
    assert "prior (candidate scope)" in first
    assert "describes the blocked population" in first or "candidate pairs" in first
    assert "recall: candidate" in first and "end-to-end" in first
    assert "not fitted" in first
