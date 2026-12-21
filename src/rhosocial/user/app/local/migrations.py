# src/rhosocial/user/app/local/migrations.py
"""Schema migrations for the local application.

The framework owns the identity and RBAC tables (``rhosocial.user.migrations``).
This module adds the tables the application attaches to the identity anchor:

- ``user_infos`` -- the example profile (username, email, display name);
- ``app_user_preferences`` -- canonical locale/timezone/currency codes;
- ``app_user_contacts`` / ``app_user_sensitive`` -- phone, national ID, address;
- ``app_user_social_accounts`` -- registered social handles.
- future application-owned tables follow the same pattern.

Deploy only the application tables (the framework ones must exist first)::

    rhosocial-activerecord migrate \\
        rhosocial.user.app.local.migrations:create_local_app_tables \\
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

from rhosocial.user._ddl import foreign_key_alter_statements
from rhosocial.user.migrations import SYNC_MIGRATIONS as CORE_SYNC_MIGRATIONS
from rhosocial.user.migrations import (
    add_foreign_keys,
    create_identity_tables,
    existing_foreign_keys,
    existing_foreign_keys_async,
)
from rhosocial.user.schema import create_statements, drop_statements

from .auth import LoginThrottle, UserAccessToken, UserSession
from .break_glass import BreakGlassRequest
from .contacts import UserContact, UserSensitive, UserSocialAccount
from .epoch import RbacEpoch
from .preferences import UserPreferences
from .profile import UserInfo
from .sync_outbox import SyncEvent

__all__ = [
    "create_local_app_tables",
    "create_local_app_tables_async",
    "create_contact_tables",
    "create_contact_tables_async",
    "create_sync_tables",
    "create_sync_tables_async",
    "create_break_glass_tables",
    "create_break_glass_tables_async",
    "create_epoch_table",
    "create_epoch_table_async",
    "create_auth_tables",
    "create_auth_tables_async",
    "add_local_app_foreign_keys",
    "add_local_app_foreign_keys_async",
    "SYNC_MIGRATIONS",
    "ASYNC_MIGRATIONS",
    "run_migrations",
    "run_migrations_async",
]

V004 = "v004_local_app_tables"
V005 = "v005_local_app_contact_tables"
V006 = "v006_local_app_sync_tables"
V007 = "v007_local_app_break_glass"
V008 = "v008_local_app_epoch"
V009 = "v009_local_app_foreign_keys"
V010 = "v010_local_app_auth_tables"

V004_MODELS = (UserInfo, UserPreferences)
V005_MODELS = (UserContact, UserSensitive, UserSocialAccount)
V006_MODELS = (SyncEvent,)
V007_MODELS = (BreakGlassRequest,)
V008_MODELS = (RbacEpoch,)
V010_MODELS = (UserSession, UserAccessToken, LoginThrottle)
APP_FK_MODELS = V004_MODELS + V005_MODELS + V006_MODELS + V007_MODELS + V008_MODELS


def _model_statements(ctx, models):
    if ctx.direction == MigrationDirection.UP:
        return create_statements(ctx.backend, sources=models)
    return drop_statements(ctx.backend, sources=models)


@migration(
    V004,
    dependencies=(create_identity_tables.__migration__.version,),
    async_variant="rhosocial.user.app.local.migrations:create_local_app_tables_async",
)
def create_local_app_tables(ctx):
    """user_infos and app_user_preferences: application tables on the anchor."""
    ctx.apply(*_model_statements(ctx, V004_MODELS))


@migration(V004, dependencies=(create_identity_tables.__migration__.version,))
async def create_local_app_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_local_app_tables`."""
    await ctx.apply(*_model_statements(ctx, V004_MODELS))


@migration(
    V005,
    dependencies=(V004,),
    async_variant="rhosocial.user.app.local.migrations:create_contact_tables_async",
)
def create_contact_tables(ctx):
    """Phone, sensitive profile and registered social accounts."""
    ctx.apply(*_model_statements(ctx, V005_MODELS))


@migration(V005, dependencies=(V004,))
async def create_contact_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_contact_tables`."""
    await ctx.apply(*_model_statements(ctx, V005_MODELS))


@migration(
    V006,
    dependencies=(V005,),
    async_variant="rhosocial.user.app.local.migrations:create_sync_tables_async",
)
def create_sync_tables(ctx):
    """Durable outbox for tracker directory status changes."""
    ctx.apply(*_model_statements(ctx, V006_MODELS))


@migration(V006, dependencies=(V005,))
async def create_sync_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_sync_tables`."""
    await ctx.apply(*_model_statements(ctx, V006_MODELS))


@migration(
    V007,
    dependencies=(V006,),
    async_variant="rhosocial.user.app.local.migrations:create_break_glass_tables_async",
)
def create_break_glass_tables(ctx):
    """Two-person break-glass request records."""
    ctx.apply(*_model_statements(ctx, V007_MODELS))


@migration(V007, dependencies=(V006,))
async def create_break_glass_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_break_glass_tables`."""
    await ctx.apply(*_model_statements(ctx, V007_MODELS))


@migration(
    V008,
    dependencies=(V007,),
    async_variant="rhosocial.user.app.local.migrations:create_epoch_table_async",
)
def create_epoch_table(ctx):
    """Singleton RBAC epoch row."""
    ctx.apply(*_model_statements(ctx, V008_MODELS))


@migration(V008, dependencies=(V007,))
async def create_epoch_table_async(ctx):
    """Asynchronous counterpart of :func:`create_epoch_table`."""
    await ctx.apply(*_model_statements(ctx, V008_MODELS))


@migration(
    V010,
    dependencies=(V009,),
    async_variant="rhosocial.user.app.local.migrations:create_auth_tables_async",
)
def create_auth_tables(ctx):
    """Revocable sessions, personal access tokens and login throttles."""
    ctx.apply(*_model_statements(ctx, V010_MODELS))


@migration(V010, dependencies=(V009,))
async def create_auth_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_auth_tables`."""
    await ctx.apply(*_model_statements(ctx, V010_MODELS))


@migration(
    V009,
    dependencies=(V008, add_foreign_keys.__migration__.version),
    async_variant="rhosocial.user.app.local.migrations:add_local_app_foreign_keys_async",
)
def add_local_app_foreign_keys(ctx):
    """Add the application tables' foreign keys to older databases.

    ``user_infos`` and the app-owned tables point at ``users``; a table built
    now carries the constraint inline, so this only fills the gap on a schema
    created before them.
    """
    if ctx.direction != MigrationDirection.UP:
        return
    models = APP_FK_MODELS
    existing = existing_foreign_keys(ctx.backend, models)
    ctx.apply(*foreign_key_alter_statements(ctx.backend, models, existing))


@migration(V009, dependencies=(V008, add_foreign_keys.__migration__.version))
async def add_local_app_foreign_keys_async(ctx):
    """Asynchronous counterpart of :func:`add_local_app_foreign_keys`."""
    if ctx.direction != MigrationDirection.UP:
        return
    models = APP_FK_MODELS
    existing = await existing_foreign_keys_async(ctx.backend, models)
    await ctx.apply(*foreign_key_alter_statements(ctx.backend, models, existing))


SYNC_MIGRATIONS = tuple(CORE_SYNC_MIGRATIONS) + (
    create_local_app_tables,
    create_contact_tables,
    create_sync_tables,
    create_break_glass_tables,
    create_epoch_table,
    add_local_app_foreign_keys,
    create_auth_tables,
)
ASYNC_MIGRATIONS = tuple(CORE_SYNC_MIGRATIONS) + (
    create_local_app_tables,
    create_contact_tables,
    create_sync_tables,
    create_break_glass_tables,
    create_epoch_table,
    add_local_app_foreign_keys,
    create_auth_tables,
)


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
        functions or ASYNC_MIGRATIONS,
        direction=direction,
        record_store=record_store,
        dry_run=dry_run,
    )
