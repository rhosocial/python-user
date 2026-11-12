# src/rhosocial/user/cli/__init__.py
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

from ._common import add_connection_args, resolve_backend
from . import identity as _identity_cli
from . import rbac as _rbac_cli


def cmd_init(args):
    from rhosocial.user._ddl import create_all

    resolve_backend(args)
    if not args.skip_existing:
        print("Refusing to run: tables may already exist on the target. "
              "Re-run with --skip-existing for an idempotent deployment.",
              file=sys.stderr)
        sys.exit(1)
    report = create_all(resolve_backend(args),
                        on_exists="skip" if args.skip_existing else "error")
    print(f"created : {', '.join(report['created']) or '(none)'}")
    if report["skipped"]:
        print(f"skipped : {', '.join(report['skipped'])} (already exist)")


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
    print(f"\n{total} table(s) across {len(domains)} domain(s) "
          f"will be created by `rar-user init`.")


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
    p = sub.add_parser("init",
                       help="Create all registered tables (deployment)")
    p.set_defaults(cli_subcommand=None, command="init")
    p.add_argument("--skip-existing", action="store_true",
                   help="Idempotent re-run: skip tables that already exist")
    leaf(p, cmd_init, "init")

    schema_p = sub.add_parser("schema", help="Schema introspection")
    schema_p.set_defaults(func=None, command="schema")
    schema_sub = schema_p.add_subparsers()
    sp = schema_sub.add_parser("show",
                               help="Registered tables grouped by domain")
    sp.set_defaults(func=cmd_schema_show)

    # domain groups (each module wires its own verbs) -----------------------
    _identity_cli.register(group("user", "User identity management"))
    _rbac_cli.register(group("role", "Role management"),
                       group("permission", "Permission management"))

    # flat high-frequency verbs ----------------------------------------------
    p = sub.add_parser("check", help="Check user permission")
    p.add_argument("--user", type=int, required=True)
    p.add_argument("--action", required=True)
    p.add_argument("--resource", required=True)
    p.add_argument("--instance", default=None)
    p.add_argument("--explain", action="store_true",
                   help="Show which roles/permissions produced the decision")
    leaf(p, _rbac_cli.cmd_check, "check")

    p = sub.add_parser("matrix", help="Print permission matrix")
    leaf(p, _rbac_cli.cmd_matrix, "matrix")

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
