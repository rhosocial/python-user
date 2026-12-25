# apps/user_app/src/rhosocial/user_app/cli/identity.py
"""User identity commands."""

import sys

from rhosocial.user.identity.models import User
from rhosocial.user_app.profile import (
    UserInfo, user_info, create_user,
)

from ._common import resolve_backend


def _load_user(args):
    resolve_backend(args)
    u = User.find_one(args.id)
    if u is None:
        print(f"User id={args.id} not found", file=sys.stderr)
        sys.exit(1)
    return u


def cmd_create(args):
    resolve_backend(args)
    email = args.email or f"{args.username}@users.local"
    try:
        u = create_user(args.username, email,
                        display_name=args.display_name,
                        status=args.status)
    except Exception as exc:
        print(f"Error creating user: {exc}", file=sys.stderr)
        sys.exit(1)
    if args.password:
        from rhosocial.user.identity.password import set_password
        set_password(u, args.password)
    print(f"Created user id={u.id} username={args.username}")


def cmd_list(args):
    resolve_backend(args)
    rows = UserInfo.query().all()
    if not rows:
        print("(no users)")
        return
    for i in rows:
        label = f" ({i.display_name})" if i.display_name else ""
        print(f"{i.user_id}\t{i.username}\t{i.email}\t{i.status}{label}")


def cmd_show(args):
    u = _load_user(args)
    info = user_info(u)
    print(f"id={u.id}")
    if info is None:
        print("(no profile row)")
        print("account=not-active (a profile row is required to sign in)")
        return
    print(f"username={info.username}")
    print(f"email={info.email}")
    print(f"display_name={info.display_name}")
    print(f"status={info.status}")


def _set_status(args, status: str):
    u = _load_user(args)
    from rhosocial.user_app.management import set_user_status
    from rhosocial.user_app.keycloak_admin import KeycloakAdminError

    try:
        set_user_status(u.id, status)
    except (ValueError, KeycloakAdminError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"User id={u.id} status={status}")


def cmd_activate(args):
    _set_status(args, "active")


def cmd_deactivate(args):
    _set_status(args, "disabled")


def cmd_set_password(args):
    u = _load_user(args)
    from rhosocial.user.identity.password import set_password
    set_password(u, args.password)
    print(f"Password rotated for user id={u.id}")


def cmd_link(args):
    resolve_backend(args)
    u = User.find_one(args.id)
    if u is None:
        print(f"User id={args.id} not found", file=sys.stderr)
        sys.exit(1)
    from rhosocial.user.identity.federation import link_external_identity
    try:
        row = link_external_identity(u, args.provider, args.subject,
                                     display_name=args.display_name)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"Linked {row.provider}/{row.subject} -> user={u.id}")


def cmd_unlink(args):
    resolve_backend(args)
    u = User.find_one(args.id)
    if u is None:
        print(f"User id={args.id} not found", file=sys.stderr)
        sys.exit(1)
    from rhosocial.user.identity.federation import unlink_external_identity
    n = unlink_external_identity(u, args.provider, args.subject)
    print(f"Unlinked {n} link(s): provider={args.provider} "
          f"subject={args.subject}")


def cmd_identities(args):
    resolve_backend(args)
    u = User.find_one(args.id)
    if u is None:
        print(f"User id={args.id} not found", file=sys.stderr)
        sys.exit(1)
    from rhosocial.user.identity.federation import list_external_identities
    rows = list_external_identities(u)
    if not rows:
        print("(no external identities)")
        return
    for r in rows:
        label = f" ({r.display_name})" if r.display_name else ""
        print(f"{r.provider}/{r.subject}{label}")


def register(group_parser):
    sub = group_parser.add_subparsers()

    sp = sub.add_parser("create", help="Create a user and its profile row")
    sp.add_argument("--username", required=True,
                    help="Login name; the local sign-in form asks for this")
    sp.add_argument("--email", default=None,
                    help="Unique address; defaults to <username>@users.local")
    sp.add_argument("--display-name", default=None)
    sp.add_argument("--status", default="active")
    sp.add_argument("--password", default=None,
                    help="If given, provisions a password credential")
    sp.set_defaults(func=cmd_create)

    sp = sub.add_parser("list", help="List users")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("show", help="Show one user")
    sp.add_argument("--id", type=int, required=True)
    sp.set_defaults(func=cmd_show)

    sp = sub.add_parser("activate", help="Set profile status to active")
    sp.add_argument("--id", type=int, required=True)
    sp.set_defaults(func=cmd_activate)

    sp = sub.add_parser("deactivate", help="Set profile status to disabled")
    sp.add_argument("--id", type=int, required=True)
    sp.set_defaults(func=cmd_deactivate)

    sp = sub.add_parser("set-password", help="Rotate a password credential")
    sp.add_argument("--id", type=int, required=True)
    sp.add_argument("--password", required=True)
    sp.set_defaults(func=cmd_set_password)

    for verb, fn, extra in (
        ("link", cmd_link, [("--subject", True), ("--display-name", False)]),
        ("unlink", cmd_unlink, [("--subject", True)]),
        ("identities", cmd_identities, []),
    ):
        sp = sub.add_parser(verb,
                            help=fn.__doc__ or f"{verb} external identity")
        sp.add_argument("--id", type=int, required=True)
        sp.add_argument("--provider", required=True)
        for flag, req in extra:
            sp.add_argument(flag, required=req)
        sp.set_defaults(func=fn)
