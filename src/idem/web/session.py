"""Per-browser-tab session state. In memory only; discarded when the tab disconnects.

Nothing here is written to disk, browser storage, URLs or logs.
"""

from __future__ import annotations

import secrets
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class RunRecord:
    at: str
    page: str
    summary: str
    status: str


@dataclass
class Session:
    id: str = field(default_factory=lambda: secrets.token_hex(4))
    history: deque[RunRecord] = field(default_factory=lambda: deque(maxlen=25))
    #: Per-page form state so configuration survives navigation within the session.
    forms: dict[str, dict[str, Any]] = field(default_factory=dict)
    nav_links: dict[str, Any] = field(default_factory=dict)
    active: str = "overview"
    cancel_event: threading.Event | None = None
    _test_key: bytes | None = None
    key_generation: int = 0
    closed: bool = False
    #: Session-only computed objects (datasets, fitted models). Never shown, exported or logged.
    cache: dict[str, Any] = field(default_factory=dict)

    def form(self, page: str, defaults: dict[str, Any]) -> dict[str, Any]:
        state = self.forms.setdefault(page, {})
        for k, v in defaults.items():
            state.setdefault(k, v)
        return state

    def reset_form(self, page: str) -> None:
        self.forms.pop(page, None)

    def record(self, page: str, summary: str, status: str) -> None:
        """Record a run. ``summary`` must not contain input values."""
        self.history.appendleft(
            RunRecord(datetime.now().strftime("%H:%M:%S"), page, summary, status)
        )

    def test_key(self) -> bytes:
        """Synthetic, session-only 32-byte key. Never displayed, exported or persisted."""
        if self._test_key is None:
            self._test_key = secrets.token_bytes(32)
            self.key_generation += 1
        return self._test_key

    def regenerate_key(self) -> None:
        self._test_key = None
        self.test_key()

    def close(self) -> None:
        self.closed = True
        if self.cancel_event is not None:
            self.cancel_event.set()
        self._test_key = None
        self.forms.clear()
        self.cache.clear()
        self.history.clear()
        self.nav_links.clear()
