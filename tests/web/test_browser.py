"""Real-browser smoke tests (Playwright + locally installed Chrome).

Skipped automatically when Playwright or a local Chrome is unavailable. Set
``IDEM_SCREENSHOT_DIR`` to keep screenshots (e.g. ``media/screenshots``).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("nicegui")
sync_api = pytest.importorskip("playwright.sync_api")

ROUTES = [
    "/",
    "/text",
    "/address",
    "/organization",
    "/canonicalization",
    "/opaque-id",
    "/similarity",
    "/phonetics",
    "/catalog",
    "/blocking",
    "/matching",
    "/resolution",
    "/pipeline",
    "/comparison",
    "/model",
    "/inspector",
    "/evaluation",
    "/benchmarks",
]
RUN_LABELS = (
    "Process address",
    "Run transformations",
    "Normalize",
    "Canonicalize and compare",
    "Generate tokens",
    "Run comparison",
    "Encode names",
    "Generate candidates",
    "Run matching",
    "Run the end-to-end demo",
    "Run EM",
    "Build and validate model",
    "Split, fit and evaluate held-out pairs",
    "Fit corpus and compare",
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    port = _free_port()
    cwd = tmp_path_factory.mktemp("lab")  # keeps any framework files out of the repository
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "idem.web", "--host", "127.0.0.1", "--port", str(port)],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        # NiceGUI treats PYTEST_* variables as "running under pytest" and would not start a server.
        env={k: v for k, v in os.environ.items() if not k.startswith(("PYTEST", "NICEGUI"))},
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base, timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield base
    proc.terminate()
    output = proc.communicate(timeout=10)[0]
    assert "Traceback" not in output, output


@pytest.fixture(scope="module")
def browser() -> Iterator[object]:
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="chrome", headless=True)
        except Exception as exc:
            pytest.skip(f"local Chrome not available: {exc}")
        yield b
        b.close()


def _shot_dir(tmp_path: Path) -> Path:
    target = os.environ.get("IDEM_SCREENSHOT_DIR")
    path = Path(target) if target else tmp_path
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_all_screens_offline_and_error_free(server: str, browser: object, tmp_path: Path) -> None:
    page = browser.new_page(viewport={"width": 1440, "height": 1000})  # type: ignore[attr-defined]
    external: list[str] = []
    errors: list[str] = []
    page.on(
        "request",
        lambda r: (
            external.append(r.url)
            if not r.url.startswith(("http://127.0.0.1", "ws://127.0.0.1", "data:", "blob:"))
            else None
        ),
    )
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    shots = _shot_dir(tmp_path)
    for route in ROUTES:
        page.goto(server + route)
        page.wait_for_load_state("networkidle")
        button = page.locator(", ".join(f"button:has-text('{label}')" for label in RUN_LABELS))
        if route != "/benchmarks" and button.count():
            button.first.click()
            page.wait_for_timeout(1200)
        page.screenshot(path=str(shots / f"{route.strip('/') or 'overview'}.png"), full_page=True)
    assert external == [], external
    assert errors == [], errors


def test_docs_page_renders_mermaid_offline(server: str, browser: object) -> None:
    page = browser.new_page(viewport={"width": 1280, "height": 900})  # type: ignore[attr-defined]
    external: list[str] = []
    page.on(
        "request",
        lambda r: (
            external.append(r.url)
            if not r.url.startswith(("http://127.0.0.1", "ws://127.0.0.1", "data:", "blob:"))
            else None
        ),
    )
    page.goto(server + "/docs")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1000)
    assert page.locator(".idem-doc svg").count() >= 1  # Mermaid flowchart rendered locally
    page.locator("a:has-text('ADR-0005')").first.click()
    page.wait_for_timeout(800)
    assert "ADR-0005" in page.locator(".idem-doc h1").first.inner_text()
    assert external == [], external


def test_theme_keyboard_and_narrow_layout(server: str, browser: object, tmp_path: Path) -> None:
    page = browser.new_page(viewport={"width": 1440, "height": 900})  # type: ignore[attr-defined]
    page.goto(server + "/similarity")
    page.wait_for_load_state("networkidle")
    assert "body--dark" in (page.locator("body").get_attribute("class") or "")
    page.get_by_label("Toggle light/dark theme").click()
    page.wait_for_timeout(300)
    assert "body--light" in (page.locator("body").get_attribute("class") or "")
    page.screenshot(path=str(_shot_dir(tmp_path) / "similarity-light.png"), full_page=True)
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement && document.activeElement.tagName") in (
        "BUTTON",
        "A",
        "INPUT",
    )
    narrow = browser.new_page(viewport={"width": 390, "height": 860})  # type: ignore[attr-defined]
    narrow.goto(server + "/address")
    narrow.wait_for_load_state("networkidle")
    narrow.wait_for_timeout(500)
    box = narrow.locator("aside.q-drawer").bounding_box()
    assert box is None or box["x"] + box["width"] <= 1, (
        f"drawer should start collapsed on phones: {box}"
    )
    width = narrow.evaluate("document.documentElement.scrollWidth")
    assert width <= 400, f"horizontal scroll at phone width: {width}px"
    narrow.screenshot(path=str(_shot_dir(tmp_path) / "address-narrow.png"), full_page=True)
