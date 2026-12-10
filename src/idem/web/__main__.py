"""``python -m idem.web [--host 127.0.0.1] [--port 8080] [--open]``."""

from __future__ import annotations

import argparse
import ipaddress
import sys

from idem.web import WEB_EXTRA_HINT


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m idem.web", description="Run IDEM Lab locally.")
    parser.add_argument(
        "--host", default="127.0.0.1", help="bind address (default: loopback 127.0.0.1)"
    )
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--open", action="store_true", help="open a browser tab on start")
    args = parser.parse_args(argv)
    try:
        from idem.web.app import run_app
    except ImportError:
        print(WEB_EXTRA_HINT, file=sys.stderr)
        return 2
    if not is_loopback(args.host):
        print(
            f"WARNING: binding to non-loopback address {args.host}; IDEM Lab has no authentication. "
            "Only do this on a trusted network.",
            file=sys.stderr,
        )
    run_app(args.host, args.port, show=args.open)
    return 0


if __name__ in ("__main__", "__mp_main__"):
    raise SystemExit(main())
