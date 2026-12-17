# apps/user_app/src/rhosocial/user_app/cli/sample.py
"""`rar-user sample` — the reference application's demo organisation."""

from ._common import add_connection_args, resolve_backend


def seed(args):
    """Create the sample users, groups, roles and scoped administrators."""
    from rhosocial.user_app.sample import seed_sample_organization

    backend = resolve_backend(args)
    report = seed_sample_organization(backend)
    data = report.as_dict()
    print(
        "created : "
        f"users={data['users']} groups={data['groups']} "
        f"user_roles={data['user_roles']} group_roles={data['group_roles']} "
        f"memberships={data['memberships']} relations={data['relations']} "
        f"contacts={data['contacts']} sensitive={data['sensitive']} "
        f"social={data['social_accounts']}"
    )
    if data["skipped"]:
        print("skipped : " + ", ".join(sorted(set(data["skipped"]))))
        print("hint    : run `rar-user init --seed` to create the default roles")


def register(group_parser):
    sub = group_parser.add_subparsers()
    p = sub.add_parser("seed", help="Create the sample organisation (idempotent)")
    add_connection_args(p)
    p.set_defaults(func=seed, command="sample.seed")
