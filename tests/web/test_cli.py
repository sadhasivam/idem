from __future__ import annotations

import builtins
from typing import Any

import pytest

from idem.web import REMOTE_OPT_IN_FLAG, WEB_EXTRA_HINT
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


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com", ""])  # noqa: S104
def test_non_loopback_refused_without_opt_in(
    host: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started: list[object] = []
    monkeypatch.setitem(
        __import__("sys").modules,
        "idem.web.app",
        type("FakeApp", (), {"run_app": staticmethod(lambda *a, **k: started.append(a))}),
    )
    assert main(["--host", host]) == 2
    assert started == []
    err = capsys.readouterr().err
    assert "refusing to bind" in err and REMOTE_OPT_IN_FLAG in err


def test_non_loopback_requires_explicit_flag(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    monkeypatch.setitem(
        __import__("sys").modules,
        "idem.web.app",
        type("FakeApp", (), {"run_app": staticmethod(lambda *a, **k: calls.append((a, k)))}),
    )
    assert main(["--host", "0.0.0.0", REMOTE_OPT_IN_FLAG, "--port", "9"]) == 0  # noqa: S104
    assert calls == [(("0.0.0.0", 9), {"show": False, "allow_remote": True})]  # noqa: S104
    assert "no authentication" in capsys.readouterr().err
    calls.clear()
    assert main([]) == 0
    assert calls == [(("127.0.0.1", 8080), {"show": False, "allow_remote": False})]


def test_run_app_enforces_loopback_without_cli() -> None:
    pytest.importorskip("nicegui")
    from idem.web import RemoteBindRefused
    from idem.web.app import run_app

    with pytest.raises(RemoteBindRefused):
        run_app("0.0.0.0")  # noqa: S104
