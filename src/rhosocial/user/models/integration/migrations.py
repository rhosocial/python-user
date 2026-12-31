# src/rhosocial/user/models/integration/migrations.py
"""Schema migrations for the directory integration tables.

Two versions, in the order a deployment needs them:

- ``v010_directory_deletions`` -- the tombstone table the control plane writes;
- ``v011_app_directory_projection`` -- the tables an application projects a
  snapshot into.

Neither table points at the identity domain, so the group runs on its own; a
deployment that only projects a directory still needs the first migration,
because an incremental snapshot is meaningless without the tombstones.

Deploy with the backend CLI (class migrations; ``named-migration`` is where
typed DDL runs)::

    python -m rhosocial.activerecord.backend.impl.<backend> named-migration \\
        rhosocial.user.models.integration.migrations --all --record-store migrations.json

These functions are the programmatic form: an application that already holds a
configured backend calls :func:`run_migrations` / :func:`run_migrations_async`
directly.
"""

from typing import Optional, Sequence

from rhosocial.activerecord.backend.migration import (
    MigrationDirection,
    migration,
    run_migration_group,
    run_migration_group_async,
)

from ..impl.postgres.schema import create_statements, drop_statements
from . import projection as _projection  # noqa: F401  (registers app_* tables)
from . import tombstones as _tombstones  # noqa: F401  (registers directory_deletions)
from .projection import AppGroup, AppGroupMember, AppUser, DirectoryState
from .tombstones import DirectoryDeletionRow

__all__ = [
    "V010",
    "V011",
    "DELETION_MODELS",
    "PROJECTION_MODELS",
    "create_directory_deletions",
    "create_directory_projection_tables",
    "create_directory_deletions_async",
    "create_directory_projection_tables_async",
    "SYNC_MIGRATIONS",
    "ASYNC_MIGRATIONS",
    "run_migrations",
    "run_migrations_async",
]

V010 = "v010_directory_deletions"
V011 = "v011_app_directory_projection"

#: Tables the tombstone migration owns.
DELETION_MODELS = (DirectoryDeletionRow,)
#: Tables the projection migration owns.
PROJECTION_MODELS = (AppUser, AppGroup, AppGroupMember, DirectoryState)


@migration(
    V010,
    async_variant="rhosocial.user.models.integration.migrations:create_directory_deletions_async",
)
def create_directory_deletions(ctx):
    """The append-only ``directory_deletions`` table."""
    if ctx.direction == MigrationDirection.UP:
        statements = create_statements(ctx.backend, sources=DELETION_MODELS)
    else:
        statements = drop_statements(ctx.backend, sources=DELETION_MODELS)
    ctx.apply(*statements)


@migration(
    V011,
    dependencies=(V010,),
    async_variant=(
        "rhosocial.user.models.integration.migrations:create_directory_projection_tables_async"
    ),
)
def create_directory_projection_tables(ctx):
    """``app_users`` / ``app_groups`` / ``app_group_members`` / ``directory_state``."""
    if ctx.direction == MigrationDirection.UP:
        statements = create_statements(ctx.backend, sources=PROJECTION_MODELS)
    else:
        statements = drop_statements(ctx.backend, sources=PROJECTION_MODELS)
    ctx.apply(*statements)


@migration(V010)
async def create_directory_deletions_async(ctx):
    """Asynchronous counterpart of :func:`create_directory_deletions`."""
    if ctx.direction == MigrationDirection.UP:
        statements = create_statements(ctx.backend, sources=DELETION_MODELS)
    else:
        statements = drop_statements(ctx.backend, sources=DELETION_MODELS)
    await ctx.apply(*statements)


@migration(V011, dependencies=(V010,))
async def create_directory_projection_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_directory_projection_tables`."""
    if ctx.direction == MigrationDirection.UP:
        statements = create_statements(ctx.backend, sources=PROJECTION_MODELS)
    else:
        statements = drop_statements(ctx.backend, sources=PROJECTION_MODELS)
    await ctx.apply(*statements)


SYNC_MIGRATIONS = (create_directory_deletions, create_directory_projection_tables)
ASYNC_MIGRATIONS = (
    create_directory_deletions_async,
    create_directory_projection_tables_async,
)


def run_migrations(
    backend,
    direction: MigrationDirection = MigrationDirection.UP,
    *,
    functions: Optional[Sequence] = None,
    dry_run: bool = False,
    record_store=None,
):
    """Run this group's sync migrations and return its ``MigrationGroupResult``."""
    return run_migration_group(
        backend,
        functions or SYNC_MIGRATIONS,
        direction=direction,
        record_store=record_store,
        dry_run=dry_run,
    )


async def run_migrations_async(
    backend,
    direction: MigrationDirection = MigrationDirection.UP,
    *,
    functions: Optional[Sequence] = None,
    dry_run: bool = False,
    record_store=None,
):
    """Asynchronous counterpart of :func:`run_migrations`."""
    return await run_migration_group_async(
        backend,
        functions or SYNC_MIGRATIONS,
        direction=direction,
        record_store=record_store,
        dry_run=dry_run,
    )
