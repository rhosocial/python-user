# apps/user_app/src/rhosocial/user_app/cli/sync.py
"""`rar-user sync flush` -- retry tracker directory status changes."""

import sys

from ._common import add_connection_args, resolve_backend


def flush(args):
    """Deliver due outbox rows to the tracker directory."""
    from rhosocial.user_app.directory_sync import flush_pending_sync

    resolve_backend(args)
    try:
        delivered = flush_pending_sync()
    except Exception as exc:  # noqa: BLE001 - CLI reports one sentence
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"delivered={delivered}")


def register(group_parser):
    sub = group_parser.add_subparsers()
    p = sub.add_parser("flush", help="Retry pending directory sync events")
    add_connection_args(p)
    p.set_defaults(func=flush, command="sync.flush")
