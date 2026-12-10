"""IDEM Lab - interactive engineering workbench for the IDEM SDK (``idem.web``).

Optional: install with the ``web`` extra (``idem-er[web]``). The core SDK never
imports this package. Launch with ``python -m idem.web --host 127.0.0.1 --port 8080``.

This package is a *consumer* of the public SDK API: every result shown in the UI
comes from an SDK call; no matching or normalization logic is implemented here.
"""

WEB_EXTRA_HINT = "IDEM Lab needs the optional web dependencies: install 'idem-er[web]'."
