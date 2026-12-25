# src/rhosocial/user/ddl/migrations.py
"""This library's schema as named migrations, applied by the backend CLI.

Each class here is a :class:`NamedMigration`: it names a version, its
prerequisites, and the ordered steps that create or remove the tables of one
capability domain.  A step is a named query of
:mod:`rhosocial.user.ddl.queries`, so the schema keeps a single definition even
though two CLIs offer it.

Apply it with the *backend* CLI (the shipped PostgreSQL backend, against a
named connection)::

    python -m rhosocial.activerecord.backend.impl.postgres named-migration \\
        rhosocial.user.ddl.migrations --all \\
        --named-connection connections.production \\
        --record-store user-migrations.json

``--dry-run`` prints every rendered statement without writing, and
``--direction down`` removes the tables in reverse order.  The same classes run
in-process through ``NamedMigrationResolver`` / ``MigrationRunner`` when an
application already holds a backend.

Importing this module imports the capability modules, so the tables it
migrates are the ones the deployment opted into.
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

from rhosocial.activerecord.backend.migration import (
    MigrationContext,
    NamedMigration,
)

from .. import audit as _audit  # noqa: F401  (registers audit_log)
from .._ddl import ForeignKeyCatalog
from .._sources import models_for_domain
from ..identity import deletion as _deletion  # noqa: F401
from ..identity import federation as _federation  # noqa: F401
from ..identity import password as _password  # noqa: F401
from ..identity import profile as _profile  # noqa: F401  (registers user_infos)
from ..identity import token as _token  # noqa: F401  (registers local_tokens)
from ..rbac import audits as _rbac_audits  # noqa: F401
from ..rbac import groups as _groups  # noqa: F401
from ..rbac import rebac as _rebac  # noqa: F401
from .queries import NamedStatements

__all__ = [
    "SchemaMigration",
    "ForeignKeyRepair",
    "IdentityTables",
    "RbacTables",
    "AuditTables",
    "CoreForeignKeys",
]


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

    version = "v001_identity_tables"
    domain = "identity"


class RbacTables(SchemaMigration):
    """Roles, permissions, the joins, groups, relation tuples, audits."""

    version = "v002_rbac_tables"
    dependencies = ["v001_identity_tables"]
    domain = "rbac"


class AuditTables(SchemaMigration):
    """The append-only ``audit_log`` table."""

    version = "v003_audit_tables"
    dependencies = ["v001_identity_tables", "v002_rbac_tables"]
    domain = "audit"


class CoreForeignKeys(ForeignKeyRepair):
    """Add the framework tables' declared foreign keys if they are missing."""

    version = "v004_foreign_keys"
    dependencies = ["v003_audit_tables"]
    domains = ("identity", "rbac", "audit")
    models = ()
