"""IDEM Lab - interactive engineering workbench for the IDEM SDK (``idem.web``).

Optional: install with the ``web`` extra (``idem-er[web]``). The core SDK never
imports this package. Launch with ``python -m idem.web --host 127.0.0.1 --port 8080``.

This package is a *consumer* of the public SDK API: every result shown in the UI
comes from an SDK call; no matching or normalization logic is implemented here.
"""

import ipaddress

WEB_EXTRA_HINT = "IDEM Lab needs the optional web dependencies: install 'idem-er[web]'."
REMOTE_OPT_IN_FLAG = "--allow-unauthenticated-remote"
REMOTE_REFUSED = (
    "refusing to bind IDEM Lab to a non-loopback address: it has no authentication. "
    f"Use 127.0.0.1 / ::1 / localhost, or pass {REMOTE_OPT_IN_FLAG} to expose it deliberately "
    "on a trusted network."
)


def is_loopback(host: str) -> bool:
    """True only for ``localhost`` and loopback IP literals. Other hostnames count as remote."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class RemoteBindRefused(RuntimeError):
    """A non-loopback bind was requested without the explicit opt-in."""
