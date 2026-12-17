# apps/user_app/src/rhosocial/user_app/cli/epoch.py
"""`rar-user epoch show` -- the shared RBAC mutation version."""

from ._common import add_connection_args, resolve_backend


def show(args):
    from rhosocial.user_app.epoch import read_epoch

    resolve_backend(args)
    print(f"version={read_epoch()}")


def register(group_parser):
    sub = group_parser.add_subparsers()
    p = sub.add_parser("show", help="Print the shared RBAC epoch")
    add_connection_args(p)
    p.set_defaults(func=show, command="epoch.show")
