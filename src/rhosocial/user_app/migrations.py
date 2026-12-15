# src/rhosocial/user_app/migrations.py
"""Schema migrations for the default application.

The framework owns the identity and RBAC tables (``rhosocial.user.migrations``).
This module adds the tables the application attaches to the identity anchor:

- ``user_infos`` -- the example profile (username, email, display name);
- ``app_user_preferences`` -- canonical locale/timezone/currency codes;
- future application-owned tables follow the same pattern.

Deploy only the application tables (the framework ones must exist first)::

    rhosocial-activerecord migrate \\
        rhosocial.user_app.migrations:create_user_app_tables \\
        --backend-class <backend> --config-class <config> --config ...

Tests and applications holding a configured backend should call
:func:`run_migrations`, which runs the framework group followed by the
application group in one call.
"""

from typing import Optional, Sequence

from rhosocial.activerecord.backend.migration import (
    MigrationDirection,
    migration,
    run_migration_group,
    run_migration_group_async,
)
from rhosocial.user.migrations import (
    SYNC_MIGRATIONS as CORE_SYNC_MIGRATIONS,
    create_identity_tables,
)
from rhosocial.user.schema import create_statements, drop_statements, models_for_domain

from . import preferences as _preferences  # noqa: F401  (registers app_user_preferences)
from . import profile as _profile  # noqa: F401  (registers user_infos)

__all__ = [
    "create_user_app_tables",
    "create_user_app_tables_async",
    "SYNC_MIGRATIONS",
    "ASYNC_MIGRATIONS",
    "run_migrations",
    "run_migrations_async",
]

V004 = "v004_user_app_tables"


def _domain_statements(ctx, domain: str):
    models = models_for_domain(domain)
    if ctx.direction == MigrationDirection.UP:
        return create_statements(ctx.backend, sources=models)
    return drop_statements(ctx.backend, sources=models)


@migration(
    V004,
    dependencies=(create_identity_tables.__migration__.version,),
    async_variant="rhosocial.user_app.migrations:create_user_app_tables_async",
)
def create_user_app_tables(ctx):
    """user_infos and app_user_preferences: application tables on the anchor."""
    ctx.apply(*_domain_statements(ctx, "user_app"))


@migration(V004, dependencies=(create_identity_tables.__migration__.version,))
async def create_user_app_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_user_app_tables`."""
    await ctx.apply(*_domain_statements(ctx, "user_app"))


SYNC_MIGRATIONS = tuple(CORE_SYNC_MIGRATIONS) + (create_user_app_tables,)
ASYNC_MIGRATIONS = tuple(CORE_SYNC_MIGRATIONS) + (create_user_app_tables,)


def run_migrations(
    backend,
    direction: MigrationDirection = MigrationDirection.UP,
    *,
    functions: Optional[Sequence] = None,
    dry_run: bool = False,
    record_store=None,
):
    """Run the full application schema: framework tables, then app tables."""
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
