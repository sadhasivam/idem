"""Example-only key loading. Never embed real keys in code.

Set IDEM_EXAMPLE_KEY_HEX (64+ hex chars) to get reproducible tokens; otherwise
an ephemeral random key is used and tokens change on every run.
"""

from __future__ import annotations

import os
import secrets


def example_key() -> tuple[bytes, str]:
    value = os.environ.get("IDEM_EXAMPLE_KEY_HEX")
    if value:
        return bytes.fromhex(value), "example-env"
    return secrets.token_bytes(32), "ephemeral"
