from __future__ import annotations

import builtins
from typing import Any

import pytest

from idem.web import WEB_EXTRA_HINT
from idem.web.__main__ import is_loopback, main


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("0.0.0.0", False),  # noqa: S104 - asserting it is rejected
        ("192.168.1.10", False),
        ("example.com", False),
    ],
)
def test_loopback(host: str, ok: bool) -> None:
    assert is_loopback(host) is ok


def test_missing_web_dependencies_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_import = builtins.__import__

    def fake(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "idem.web.app":
            raise ImportError("no nicegui")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake)
    assert main(["--port", "1"]) == 2
    assert WEB_EXTRA_HINT in capsys.readouterr().err


def test_core_import_does_not_pull_web() -> None:
    import subprocess
    import sys

    code = "import idem, sys; assert not any(m.startswith(('idem.web', 'nicegui')) for m in sys.modules)"
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603
