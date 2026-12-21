# src/rhosocial/user/app/local/cli/admin.py
"""`rar-user admin` -- bootstrap the first local identity administrator."""

from __future__ import annotations

import getpass
import sys

from ._common import add_connection_args, resolve_backend


def _read_password(args) -> str:
    if args.password is not None:
        return args.password
    if getattr(args, "password_stdin", False):
        return sys.stdin.readline().rstrip("\r\n")
    return getpass.getpass("Password: ")


def cmd_admin_create(args) -> None:
    """Create the first identity_admin with an explicit password."""
    resolve_backend(args)
    from rhosocial.user.app.local.admin import (
        PasswordPolicyError,
        create_identity_admin,
    )

    password = _read_password(args)
    try:
        user = create_identity_admin(
            args.username,
            args.email,
            password,
            display_name=args.display_name,
        )
    except (ValueError, PasswordPolicyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"identity_admin created user_id={user.id} username={args.username}")


def register(group_parser) -> None:
    sub = group_parser.add_subparsers()
    p = sub.add_parser("create", help="Create the first identity_admin")
    p.add_argument("--username", required=True)
    p.add_argument("--email", required=True)
    p.add_argument(
        "--password",
        default=None,
        help="Password (prefer --password-stdin or the prompt)",
    )
    p.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the password from standard input",
    )
    p.add_argument("--display-name", default=None)
    p.set_defaults(
        func=cmd_admin_create, command="admin.create", cli_subcommand="admin"
    )
    add_connection_args(p)
