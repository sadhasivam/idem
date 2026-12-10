"""``python -m idem.web [--host 127.0.0.1] [--port 8080] [--open] [--allow-unauthenticated-remote]``.

Loopback-only is enforced: a non-loopback ``--host`` exits with status 2 unless
``--allow-unauthenticated-remote`` is passed as well.
"""

from __future__ import annotations

import argparse
import sys

from idem.web import REMOTE_OPT_IN_FLAG, REMOTE_REFUSED, WEB_EXTRA_HINT, is_loopback

__all__ = ["is_loopback", "main"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m idem.web", description="Run IDEM Lab locally.")
    parser.add_argument(
        "--host", default="127.0.0.1", help="bind address (default: loopback 127.0.0.1)"
    )
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--open", action="store_true", help="open a browser tab on start")
    parser.add_argument(
        REMOTE_OPT_IN_FLAG,
        dest="allow_remote",
        action="store_true",
        help="deliberately allow a non-loopback --host (the app has NO authentication)",
    )
    args = parser.parse_args(argv)
    remote = not is_loopback(args.host)
    if remote and not args.allow_remote:
        print(f"ERROR: {REMOTE_REFUSED}", file=sys.stderr)
        return 2
    try:
        from idem.web.app import run_app
    except ImportError:
        print(WEB_EXTRA_HINT, file=sys.stderr)
        return 2
    if remote:
        print(
            f"WARNING: binding to non-loopback address {args.host} ({REMOTE_OPT_IN_FLAG}); "
            "IDEM Lab has no authentication. Anyone who can reach this port can use it.",
            file=sys.stderr,
        )
    run_app(args.host, args.port, show=args.open, allow_remote=args.allow_remote)
    return 0


if __name__ in ("__main__", "__mp_main__"):
    raise SystemExit(main())
