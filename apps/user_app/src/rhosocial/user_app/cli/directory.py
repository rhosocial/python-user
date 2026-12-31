# apps/user_app/src/rhosocial/user_app/cli/directory.py
"""`rar-user directory sync` -- project the control plane's directory."""

import sys

from rhosocial.user_app.settings import EnvironmentNames

from ._common import add_connection_args, resolve_backend


def sync(args):
    """Pull one snapshot and apply it to this application's projection."""
    from rhosocial.user.integration.client import SnapshotError, SnapshotHttpClient
    from rhosocial.user.models.integration.projection import (
        AppGroup,
        AppGroupMember,
        AppUser,
        DirectoryProjector,
        DirectoryState,
    )

    backend = resolve_backend(args)
    for model in (AppUser, AppGroup, AppGroupMember, DirectoryState):
        model.__backend__ = backend

    names = EnvironmentNames.from_environment()
    base_url = args.url or names.read("DIRECTORY_URL")
    token = (
        args.token
        if args.token is not None
        else names.read("DIRECTORY_TOKEN")
    )
    if not base_url:
        print(
            f"Error: --url or {names.key('DIRECTORY_URL')} is required",
            file=sys.stderr,
        )
        sys.exit(2)

    client = SnapshotHttpClient(base_url=base_url, token=token)
    try:
        snapshot = DirectoryProjector().pull(client, since=args.since)
    except SnapshotError as exc:
        # The control plane is unavailable: this is the deployment's problem,
        # not the command's syntax, so it gets the backend-unavailable code.
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(4)
    except Exception as exc:  # noqa: BLE001 - one sentence for the operator
        print(f"Error applying the snapshot: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        client.close()

    print(
        f"version={snapshot.version} full={snapshot.full} "
        f"users={len(snapshot.users)} groups={len(snapshot.groups)} "
        f"memberships={len(snapshot.memberships)} "
        f"deletions={len(snapshot.deletions)}"
    )


def init(args):
    """Create the integration tables in this database (one-time setup)."""
    from rhosocial.user.models.integration.migrations import run_migrations

    backend = resolve_backend(args)
    record_store = None
    if args.record_store:
        from rhosocial.activerecord.backend.migration import (
            JSONFileMigrationRecordStore,
        )

        record_store = JSONFileMigrationRecordStore(args.record_store)
    try:
        result = run_migrations(backend, record_store=record_store)
    except Exception as exc:  # noqa: BLE001 - one sentence for the operator
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(8)
    applied = ",".join(result.applied) or "nothing"
    print(f"applied={applied}")


def register(group_parser):
    sub = group_parser.add_subparsers()
    i = sub.add_parser("init", help="Create the projection tables in this database")
    add_connection_args(i)
    i.add_argument(
        "--record-store",
        default="",
        help="File recording applied versions (for repeatable deploys)",
    )
    i.set_defaults(func=init, command="directory.init")
    p = sub.add_parser(
        "sync", help="Project the control plane directory into this database"
    )
    add_connection_args(p)
    p.add_argument(
        "--url", default=None, help="Control plane base URL (or USER_DIRECTORY_URL)"
    )
    p.add_argument(
        "--token", default=None, help="Service token (or USER_DIRECTORY_TOKEN)"
    )
    p.add_argument("--since", type=int, default=0, help="Cursor: last applied version")
    p.set_defaults(func=sync, command="directory.sync")
