# src/rhosocial/user/migrations.py
"""Schema migrations for rhosocial-user, written as ``@migration`` functions.

ActiveRecord supplies the mechanism only.  This module is this library's own
process: three versions, one per capability domain, each building the
statements it needs and handing them to ``ctx.apply``.  Importing this module
imports the capability modules so their tables are registered.

Function migrations are a programmatic form: an application that holds a
configured backend calls :func:`run_migrations` / :func:`run_migrations_async`
directly.  The command line runs **class** migrations
(:class:`rhosocial.activerecord.backend.migration.NamedMigration`), so a
deployment provisions the same schema from
:mod:`rhosocial.user.ddl.migrations`:

    python -m rhosocial.activerecord.backend.impl.<backend> named-migration \\
        rhosocial.user.ddl.migrations --record-store ./migrations.json --all

The two forms describe the same versions (``v001`` … ``v004``); the class
form adds the foreign-key repair step that a fresh schema already carries
inline.
"""

from typing import Optional, Sequence

from rhosocial.activerecord.backend.migration import (
    MigrationDirection,
    migration,
    run_migration_group,
    run_migration_group_async,
)

from . import audit as _audit  # noqa: F401  (registers audit_log)
from .identity import deletion as _deletion  # noqa: F401
from .identity import federation as _federation  # noqa: F401
from .identity import password as _password  # noqa: F401
from .identity import profile as _profile  # noqa: F401  (registers user_infos)
from .rbac import audits as _rbac_audits  # noqa: F401
from .rbac import groups as _groups  # noqa: F401
from .rbac import rebac as _rebac  # noqa: F401
from .schema import (
    create_statements,
    drop_statements,
    models_for_domain,
)
from ._ddl import ForeignKeyCatalog

__all__ = [
    "create_identity_tables",
    "create_rbac_tables",
    "create_audit_tables",
    "add_foreign_keys",
    "create_identity_tables_async",
    "create_rbac_tables_async",
    "create_audit_tables_async",
    "add_foreign_keys_async",
    "SYNC_MIGRATIONS",
    "ASYNC_MIGRATIONS",
    "SYNC_IDENTITY_MIGRATIONS",
    "SYNC_RBAC_MIGRATIONS",
    "SYNC_AUDIT_MIGRATIONS",
    "ASYNC_IDENTITY_MIGRATIONS",
    "ASYNC_RBAC_MIGRATIONS",
    "ASYNC_AUDIT_MIGRATIONS",
    "run_migrations",
    "run_migrations_async",
]

V001 = "v001_identity_tables"
V002 = "v002_rbac_tables"
V003 = "v003_audit_tables"
V004 = "v004_foreign_keys"


def _domain_statements(ctx, domain: str):
    models = models_for_domain(domain)
    if ctx.direction == MigrationDirection.UP:
        return create_statements(ctx.backend, sources=models)
    return drop_statements(ctx.backend, sources=models)


def _foreign_key_models():
    """Every framework model that may declare ``__foreign_keys__``."""
    return [
        model
        for domain in ("identity", "rbac", "audit")
        for model in models_for_domain(domain)
    ]


def existing_foreign_keys(backend, models):
    """``{table: {(columns, referenced_table, referenced_columns)}}``."""
    return ForeignKeyCatalog.present(backend, models)


async def existing_foreign_keys_async(backend, models):
    """Asynchronous counterpart of :func:`existing_foreign_keys`."""
    return await ForeignKeyCatalog.present_async(backend, models)


@migration(
    V001,
    async_variant="rhosocial.user.migrations:create_identity_tables_async",
)
def create_identity_tables(ctx):
    """users, password_auths, external_identities."""
    ctx.apply(*_domain_statements(ctx, "identity"))


@migration(
    V002,
    dependencies=(V001,),
    async_variant="rhosocial.user.migrations:create_rbac_tables_async",
)
def create_rbac_tables(ctx):
    """roles, permissions, joins, groups, relation tuples, permission audits."""
    ctx.apply(*_domain_statements(ctx, "rbac"))


@migration(
    V003,
    dependencies=(V001, V002),
    async_variant="rhosocial.user.migrations:create_audit_tables_async",
)
def create_audit_tables(ctx):
    """The append-only audit_log table."""
    ctx.apply(*_domain_statements(ctx, "audit"))


@migration(V001)
async def create_identity_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_identity_tables`."""
    await ctx.apply(*_domain_statements(ctx, "identity"))


@migration(V002, dependencies=(V001,))
async def create_rbac_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_rbac_tables`."""
    await ctx.apply(*_domain_statements(ctx, "rbac"))


@migration(V003, dependencies=(V001, V002))
async def create_audit_tables_async(ctx):
    """Asynchronous counterpart of :func:`create_audit_tables`."""
    await ctx.apply(*_domain_statements(ctx, "audit"))


@migration(
    V004,
    dependencies=(V003,),
    async_variant="rhosocial.user.migrations:add_foreign_keys_async",
)
def add_foreign_keys(ctx):
    """Add the declared foreign keys to databases created before they existed.

    A table built now carries them inline; this migration only fills the gap
    on an older schema, matching by referenced shape so a fresh database is not
    altered twice.
    """
    models = _foreign_key_models()
    if ctx.direction != MigrationDirection.UP:
        return
    existing = existing_foreign_keys(ctx.backend, models)
    ctx.apply(*ForeignKeyCatalog.alter_statements(ctx.backend, models, existing))


@migration(V004, dependencies=(V003,))
async def add_foreign_keys_async(ctx):
    """Asynchronous counterpart of :func:`add_foreign_keys`."""
    models = _foreign_key_models()
    if ctx.direction != MigrationDirection.UP:
        return
    existing = await existing_foreign_keys_async(ctx.backend, models)
    await ctx.apply(*ForeignKeyCatalog.alter_statements(ctx.backend, models, existing))


SYNC_IDENTITY_MIGRATIONS = (create_identity_tables, add_foreign_keys)
SYNC_RBAC_MIGRATIONS = (create_rbac_tables, add_foreign_keys)
SYNC_AUDIT_MIGRATIONS = (create_audit_tables, add_foreign_keys)
ASYNC_IDENTITY_MIGRATIONS = (create_identity_tables_async, add_foreign_keys_async)
ASYNC_RBAC_MIGRATIONS = (create_rbac_tables_async, add_foreign_keys_async)
ASYNC_AUDIT_MIGRATIONS = (create_audit_tables_async, add_foreign_keys_async)

SYNC_MIGRATIONS = (
    create_identity_tables,
    create_rbac_tables,
    create_audit_tables,
    add_foreign_keys,
)
ASYNC_MIGRATIONS = (
    create_identity_tables_async,
    create_rbac_tables_async,
    create_audit_tables_async,
    add_foreign_keys_async,
)


def run_migrations(
    backend,
    direction: MigrationDirection = MigrationDirection.UP,
    *,
    functions: Optional[Sequence] = None,
    dry_run: bool = False,
    record_store=None,
):
    """Run the sync migration group and return its ``MigrationGroupResult``.

    Ordering, dependency checks, transactions, dry-run capture and optional
    version recording come from the shared core group runner.
    """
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
    """Asynchronous counterpart of :func:`run_migrations`.

    Sync migration functions are resolved to their ``async_variant`` by the
    core group runner, so the same version identity and record store apply.
    """
    return await run_migration_group_async(
        backend,
        functions or SYNC_MIGRATIONS,
        direction=direction,
        record_store=record_store,
        dry_run=dry_run,
    )
