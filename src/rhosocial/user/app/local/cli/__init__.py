# src/rhosocial/user/app/local/cli/__init__.py
"""rar-user — global management CLI (composition root).

Two-level command grammar; every domain module exposes ``register(parser)``
receiving its own group parser, and the root aggregates. Domains never
import this package.

Deployment commands (init / schema show) live here because they span all
domains: init compiles the *registered* table set idempotently, schema show
previews it grouped by domain. Optional modules (rbac.groups / rbac.rebac /
rbac.audits) are registered only if the application imports them before
running init.
"""

import argparse
import sys

from . import admin as _admin_cli
from . import directory as _directory_cli
from . import epoch as _epoch_cli
from . import identity as _identity_cli
from . import integrity as _integrity_cli
from . import rbac as _rbac_cli
from . import sample as _sample_cli
from ._common import add_connection_args, resolve_backend


def cmd_break_glass_request(args):
    resolve_backend(args)
    from rhosocial.user.app.local.break_glass import (
        BreakGlassError,
        request_super_admin,
    )

    try:
        result = request_super_admin(
            args.user,
            reason=args.reason,
            token=args.token,
            ttl_minutes=args.ttl_minutes,
        )
    except BreakGlassError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(
        f"break-glass request id={result['request_id']} "
        f"expires_at={result['expires_at']} status={result['status']}"
    )


def cmd_break_glass_approve(args):
    resolve_backend(args)
    from rhosocial.user.app.local.break_glass import BreakGlassError, approve_request

    try:
        result = approve_request(args.request, token=args.token)
    except BreakGlassError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(
        f"break-glass approved request={result['request_id']} "
        f"user={result['user_id']} role={result['role']} "
        f"created={int(result['created'])}; rotate both break-glass tokens"
    )


def cmd_init(args):
    from rhosocial.user import audit as _audit  # noqa: F401  (registers audit_log)
    from rhosocial.user.app.local import auth as _auth  # noqa: F401
    from rhosocial.user.app.local import contacts as _contacts  # noqa: F401
    from rhosocial.user.app.local import preferences as _preferences  # noqa: F401
    from rhosocial.user.app.local import profile as _profile  # noqa: F401
    from rhosocial.user.app.local import sync_outbox as _sync_outbox  # noqa: F401
    from rhosocial.user.identity import deletion as _deletion  # noqa: F401
    from rhosocial.user.identity import federation as _federation  # noqa: F401
    from rhosocial.user.identity import password as _password  # noqa: F401
    from rhosocial.user.rbac import audits as _rbac_audits  # noqa: F401
    from rhosocial.user.rbac import groups as _groups  # noqa: F401
    from rhosocial.user.rbac import rebac as _rebac  # noqa: F401
    from rhosocial.user.schema import create_all

    backend = resolve_backend(args)
    if not args.skip_existing:
        print(
            "Refusing to run: tables may already exist on the target. "
            "Re-run with --skip-existing for an idempotent deployment.",
            file=sys.stderr,
        )
        sys.exit(1)
    report = create_all(backend, skip_existing=args.skip_existing)
    print(f"created : {', '.join(report['created']) or '(none)'}")
    if report["skipped"]:
        print(f"skipped : {', '.join(report['skipped'])} (already exist)")

    if getattr(args, "seed", True):
        from rhosocial.user.rbac.defaults import seed_default_rbac

        counts = seed_default_rbac(backend)
        seeded = ", ".join(f"{kind}={count}" for kind, count in counts.items() if count)
        print(f"seeded  : {seeded or '(none)'}")

    admin_fields = (
        getattr(args, "admin_username", None),
        getattr(args, "admin_email", None),
        getattr(args, "admin_password", None),
    )
    if any(admin_fields):
        if not all(admin_fields):
            print(
                "Error: --admin-username, --admin-email and --admin-password "
                "must be given together",
                file=sys.stderr,
            )
            sys.exit(2)
        from rhosocial.user.app.local.admin import (
            PasswordPolicyError,
            create_identity_admin,
        )

        try:
            user = create_identity_admin(*admin_fields)
        except (ValueError, PasswordPolicyError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)
        print(f"admin   : user_id={user.id} username={admin_fields[0]}")


def cmd_schema_show(args):
    from rhosocial.user.schema import registered_domains

    domains = registered_domains()
    if not domains:
        print("No tables registered (import capability modules first).")
        return
    total = 0
    for domain in sorted(domains):
        tables = sorted(domains[domain])
        total += len(tables)
        print(f"[{domain}] {len(tables)} table(s)")
        for t in tables:
            print(f"  - {t}")
    print(
        f"\n{total} table(s) across {len(domains)} domain(s) "
        f"will be created by `rar-user init`."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rar-user",
        description="User identity and RBAC management CLI",
    )
    sub = parser.add_subparsers()

    def leaf(p, func, name):
        add_connection_args(p)
        p.set_defaults(func=func, command=name)

    def group(name, help_text):
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(func=None, command=name)
        return p

    # deployment -----------------------------------------------------------
    p = sub.add_parser("init", help="Create all registered tables (deployment)")
    p.set_defaults(cli_subcommand=None, command="init")
    p.add_argument(
        "--skip-existing",
        action="store_true",
        help="Idempotent re-run: skip tables that already exist",
    )
    p.add_argument(
        "--seed",
        dest="seed",
        action="store_true",
        default=True,
        help="Seed the default roles/permissions (default)",
    )
    p.add_argument(
        "--no-seed",
        dest="seed",
        action="store_false",
        help="Create tables only; leave RBAC definitions empty",
    )
    p.add_argument(
        "--admin-username",
        default=None,
        help="Also create the first identity_admin with this username",
    )
    p.add_argument("--admin-email", default=None)
    p.add_argument("--admin-password", default=None)
    leaf(p, cmd_init, "init")

    schema_p = sub.add_parser("schema", help="Schema introspection")
    schema_p.set_defaults(func=None, command="schema")
    schema_sub = schema_p.add_subparsers()
    sp = schema_sub.add_parser("show", help="Registered tables grouped by domain")
    sp.set_defaults(func=cmd_schema_show)

    # domain groups (each module wires its own verbs) -----------------------
    _identity_cli.register(group("user", "User identity management"))
    _rbac_cli.register(
        group("role", "Role management"),
        group("permission", "Permission management"),
        group("group", "Group management"),
    )
    _sample_cli.register(group("sample", "Sample organisation (demo data)"))
    _admin_cli.register(group("admin", "First-administrator bootstrap"))
    _directory_cli.register(group("directory", "Directory snapshot projection"))
    _epoch_cli.register(group("epoch", "Shared RBAC version"))

    # flat high-frequency verbs ----------------------------------------------
    bg = sub.add_parser(
        "break-glass",
        help="Two-person, short-lived super_admin recovery",
    )
    bg_sub = bg.add_subparsers()
    req = bg_sub.add_parser("request", help="Create a pending recovery request")
    req.add_argument("--user", type=int, required=True)
    req.add_argument("--reason", required=True)
    req.add_argument("--ttl-minutes", type=int, default=15)
    req.add_argument(
        "--token", default=None, help="Defaults to USER_BREAK_GLASS_REQUEST_TOKEN"
    )
    leaf(req, cmd_break_glass_request, "break-glass.request")
    approve = bg_sub.add_parser("approve", help="Approve a pending request")
    approve.add_argument("--request", type=int, required=True)
    approve.add_argument(
        "--token", default=None, help="Defaults to USER_BREAK_GLASS_APPROVE_TOKEN"
    )
    leaf(approve, cmd_break_glass_approve, "break-glass.approve")

    p = sub.add_parser("check", help="Check user permission")
    p.add_argument("--user", type=int, required=True)
    p.add_argument("--action", required=True)
    p.add_argument("--resource", required=True)
    p.add_argument("--instance", default=None)
    p.add_argument(
        "--explain",
        action="store_true",
        help="Show which roles/permissions produced the decision",
    )
    leaf(p, _rbac_cli.cmd_check, "check")

    p = sub.add_parser("matrix", help="Print permission matrix")
    leaf(p, _rbac_cli.cmd_matrix, "matrix")

    p = sub.add_parser("integrity", help="Report rows that point at a missing row")
    leaf(p, _integrity_cli.run, "integrity")

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        sys.exit(2)
    func(args)


if __name__ == "__main__":
    main()
