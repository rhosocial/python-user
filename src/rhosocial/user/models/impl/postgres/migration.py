# src/rhosocial/user/models/impl/postgres/migration.py
"""This library's schema migrations, ordered, for the one supported vendor.

PostgreSQL is the only backend this release supports, so the version history
lives here — one vendor directory, and a second vendor would be a sibling
package.  The steps themselves are named queries of
:mod:`rhosocial.user.models.impl.postgres.schema`, so the schema keeps a single
definition however it is applied.

Four versions, in the order a deployment needs them:

- ``v001_identity_tables`` — users, password credentials, external identities,
  deletions, tokens;
- ``v002_rbac_tables`` — roles, permissions, the joins, groups, relation
  tuples, decision audits;
- ``v003_audit_tables`` — the append-only ``audit_log`` table;
- ``v004_foreign_keys`` — add a declared foreign key an older database is
  still missing.

:class:`IdentityTables` and the rest are :class:`NamedMigration` subclasses:
each names its version, its prerequisites and the tables it owns, and the
*backend* CLI applies them (``named-migration`` is where typed DDL runs)::

    python -m rhosocial.activerecord.backend.impl.postgres named-migration \\
        rhosocial.user.models.impl.postgres.migration --all \\
        --named-connection connections.production \\
        --record-store user-migrations.json

``--dry-run`` prints every rendered statement without writing, ``--direction
down`` removes the tables in reverse order, and a single entry point is named by
its class FQN (``…migration.RbacTables``).  The same classes run in-process
through ``NamedMigrationResolver`` / ``MigrationRunner`` when an application
already holds a backend.

``create_identity_tables`` and its siblings are the equivalent ``@migration``
functions, the programmatic form an application calls through
:func:`run_migrations` / :func:`run_migrations_async`.  Both forms describe the
same versions; the class form adds the foreign-key repair step that a fresh
schema already carries inline.

Importing this module imports the capability modules, so the tables it migrates
are the ones the deployment opted into.
"""

from typing import Any, List, Optional, Sequence, Tuple

from rhosocial.activerecord.backend.migration import (
    MigrationContext,
    MigrationDirection,
    NamedMigration,
    migration,
    run_migration_group,
    run_migration_group_async,
)

from .... import audit as _audit  # noqa: F401  (registers audit_log)
from ...._sources import models_for_domain
from ...identity import deletion as _deletion  # noqa: F401
from ...identity import federation as _federation  # noqa: F401
from ...identity import models as _identity_models  # noqa: F401  (registers users)
from ...identity import password as _password  # noqa: F401
from ...identity import profile as _profile  # noqa: F401  (registers user_infos)
from ...identity import token as _token  # noqa: F401  (registers local_tokens)
from ...rbac import audits as _rbac_audits  # noqa: F401
from ...rbac import groups as _groups  # noqa: F401
from ...rbac import models as _rbac_models  # noqa: F401  (registers roles/permissions)
from ...rbac import rebac as _rebac  # noqa: F401
from .ddl import ForeignKeyCatalog
from .schema import NamedStatements, create_statements, drop_statements

__all__ = [
    "V001",
    "V002",
    "V003",
    "V004",
    "ASYNC_AUDIT_MIGRATIONS",
    "ASYNC_IDENTITY_MIGRATIONS",
    "ASYNC_MIGRATIONS",
    "ASYNC_RBAC_MIGRATIONS",
    "AuditTables",
    "CoreForeignKeys",
    "ForeignKeyRepair",
    "IdentityTables",
    "RbacTables",
    "SYNC_AUDIT_MIGRATIONS",
    "SYNC_IDENTITY_MIGRATIONS",
    "SYNC_MIGRATIONS",
    "SYNC_RBAC_MIGRATIONS",
    "SchemaMigration",
    "add_foreign_keys",
    "add_foreign_keys_async",
    "create_audit_tables",
    "create_audit_tables_async",
    "create_identity_tables",
    "create_identity_tables_async",
    "create_rbac_tables",
    "create_rbac_tables_async",
    "existing_foreign_keys",
    "existing_foreign_keys_async",
    "run_migrations",
    "run_migrations_async",
]

V001 = "v001_identity_tables"
V002 = "v002_rbac_tables"
V003 = "v003_audit_tables"
V004 = "v004_foreign_keys"


class SchemaMigration(NamedMigration):
    """Create or remove the tables of one domain through the named queries.

    A subclass names either a ``domain`` (every table registered for it) or an
    explicit ``models`` tuple; the version and its dependencies come from
    :class:`NamedMigration`.

    ``schema`` names the schema every step is qualified with — the table and
    every table its foreign keys reference.  ``None`` (the default) leaves the
    names unqualified, exactly as before.
    """

    domain: str = ""
    models: Tuple[Any, ...] = ()
    schema: Optional[str] = None

    def tables(self) -> Tuple[str, ...]:
        """The tables this migration covers, in creation order."""
        sources = self.models or tuple(models_for_domain(self.domain))
        return tuple(model.table_name() for model in sources)

    def up(self, ctx: MigrationContext) -> None:
        self.create_schema(ctx)
        for table in self.tables():
            self.create_tables(ctx, table)

    def down(self, ctx: MigrationContext) -> None:
        for table in reversed(self.tables()):
            self.drop_tables(ctx, table)

    def create_schema(self, ctx: MigrationContext) -> None:
        """Create the namespace every step is qualified with, when one is named.

        Idempotent (``IF NOT EXISTS``), so the group's later domain migrations
        re-apply it harmlessly.  No schema is dropped on the way down: removing
        a namespace is a deployment decision, not a table migration.
        """
        if self.schema is None:
            return
        ctx.execute(NamedStatements.CREATE_SCHEMA, params={"schema": self.schema})

    def create_tables(self, ctx: MigrationContext, table: str) -> None:
        """Execute the steps that create *table*, then its indexes."""
        for path, params in NamedStatements.create_steps(
            table, ctx.dialect, schema=self.schema
        ):
            ctx.execute(path, params=params)

    def drop_tables(self, ctx: MigrationContext, table: str) -> None:
        """Execute the step that removes *table*."""
        for path, params in NamedStatements.drop_steps(table, schema=self.schema):
            ctx.execute(path, params=params)


class ForeignKeyRepair(NamedMigration):
    """Add the declared foreign keys an older database is still missing.

    A table created now carries its foreign keys inline; this repair only fills
    the gap, matching by referenced shape so a fresh database is not altered
    twice.  It is the one migration that must read the database before it can
    say what to apply, which is why it is not a static named query.
    """

    domains: Tuple[str, ...] = ()
    models: Tuple[Any, ...] = ()

    def sources(self) -> Tuple[Any, ...]:
        """The models whose declared foreign keys this repair covers."""
        if self.models:
            return self.models
        collected: List[Any] = []
        for domain in self.domains:
            collected.extend(models_for_domain(domain))
        return tuple(collected)

    def up(self, ctx: MigrationContext) -> None:
        sources = self.sources()
        present = ForeignKeyCatalog.present(ctx.backend, sources)
        ctx.apply(*ForeignKeyCatalog.alter_statements(ctx.backend, sources, present))

    def down(self, ctx: MigrationContext) -> None:
        """Constraints keep their rows: there is nothing to undo."""
        return None


class IdentityTables(SchemaMigration):
    """``users``, password credentials, external identities, deletions, tokens."""

    version = V001
    domain = "identity"


class RbacTables(SchemaMigration):
    """Roles, permissions, the joins, groups, relation tuples, audits."""

    version = V002
    dependencies = [V001]
    domain = "rbac"


class AuditTables(SchemaMigration):
    """The append-only ``audit_log`` table."""

    version = V003
    dependencies = [V001, V002]
    domain = "audit"


class CoreForeignKeys(ForeignKeyRepair):
    """Add the framework tables' declared foreign keys if they are missing."""

    version = V004
    dependencies = [V003]
    domains = ("identity", "rbac", "audit")
    models = ()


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
    async_variant=f"{__name__}:create_identity_tables_async",
)
def create_identity_tables(ctx):
    """users, password_auths, external_identities."""
    ctx.apply(*_domain_statements(ctx, "identity"))


@migration(
    V002,
    dependencies=(V001,),
    async_variant=f"{__name__}:create_rbac_tables_async",
)
def create_rbac_tables(ctx):
    """roles, permissions, joins, groups, relation tuples, permission audits."""
    ctx.apply(*_domain_statements(ctx, "rbac"))


@migration(
    V003,
    dependencies=(V001, V002),
    async_variant=f"{__name__}:create_audit_tables_async",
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
    async_variant=f"{__name__}:add_foreign_keys_async",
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
