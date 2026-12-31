# src/rhosocial/user/ddl/queries.py
"""This library's schema, published as named queries.

Each function here is a *named query*: it takes the dialect of the backend that
will render the statement and returns one typed DDL statement built on that
dialect (:class:`~rhosocial.user._ddl.ModelDDL`).  There is one function per
statement kind, with the table (and index or column) named by a parameter, so
the whole schema has a single definition that any backend can render.

Invoke them through the backend CLI, for example (SQLite)::

    python -m rhosocial.activerecord.backend.impl.sqlite named-expression \\
        rhosocial.user.ddl.queries.create_table \\
        --db-file user.sqlite --param table=users

``--list`` and ``--describe`` work without a database; ``--dry-run`` renders
without executing.  The shared ``named-expression`` command runs any expression
that implements ``Executable``, and a DDL statement declares ``statement_type``
(``StatementType.DDL``), so a single definition can be applied or previewed on
its own.  A whole schema still goes through ``named-migration`` — see
:mod:`rhosocial.user.ddl.migrations` — or through ``resolve_named_expression``
in-process.  All three use the same functions below.

Every statement query takes ``schema`` (default ``None``): naming one qualifies
the table **and every table its foreign keys reference**, so a deployment does
not depend on the connection's ``search_path`` and cannot bind a reference to
a table in another schema.  ``None`` keeps the previous, unqualified output.

``create_schema`` is the one query without a source table: it creates the
namespace the qualified statements above live in, which is the step a fresh
database needs before the first ``CREATE TABLE "app"."…"``.  A dialect with no
schema namespace (SQLite, Firebird) refuses it here, before anything renders.

The model modules are imported inside the functions so that importing this
module registers nothing: which tables exist stays decided by whoever imports
the capability modules, exactly as for :data:`rhosocial.user._sources.SOURCES`.
"""

from __future__ import annotations

from typing import Any, Optional

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression.objects import Schema
from rhosocial.activerecord.backend.expression.statements import (
    CommentOnStatement,
    CreateIndexStatement,
    CreateSchemaStatement,
    CreateTableStatement,
    DropTableStatement,
)

from .._ddl import ModelDDL
from .._sources import SOURCES

__all__ = [
    "create_index",
    "create_schema",
    "create_table",
    "comment_on_column",
    "drop_table",
    "NamedStatements",
    "UnknownSource",
]


class UnknownSource(KeyError):
    """The requested table is not a registered DDL source.

    Raised instead of importing a model module on the caller's behalf: an
    application opts into a table by importing its capability module, and the
    named query must not quietly change that decision.
    """


class NamedStatements:
    """The dotted paths of these named queries, and their parameters.

    Callers that must name a query (a migration, an in-process application, a
    deployment script) use these paths instead of spelling the module again.
    """

    MODULE = __name__
    CREATE_SCHEMA = f"{MODULE}.create_schema"
    CREATE_TABLE = f"{MODULE}.create_table"
    CREATE_INDEX = f"{MODULE}.create_index"
    COMMENT_ON_COLUMN = f"{MODULE}.comment_on_column"
    DROP_TABLE = f"{MODULE}.drop_table"

    @classmethod
    def source(cls, table: str) -> Any:
        """The registered model that owns *table*."""
        entry = SOURCES.get(table)
        if entry is None:
            raise UnknownSource(
                f"{table!r} is not a registered DDL source; import the module "
                f"that declares it first (registered: {sorted(SOURCES)})"
            )
        return entry[1]

    @classmethod
    def create_steps(
        cls, table: str, dialect: Any, *, schema: Optional[str] = None
    ) -> tuple:
        """``((path, params), ...)`` that create *table* on *dialect*.

        The table statement inlines indexes and comments when the dialect
        supports that; otherwise the separate statements follow it, in the
        same order a reader of the declaration expects.  ``schema`` qualifies
        the table and every table it references; ``None`` leaves the model's
        own resolution in charge.
        """
        ddl = ModelDDL(cls.source(table), schema=schema)
        steps = [(cls.CREATE_TABLE, cls._qualified({"table": table}, schema))]
        if not ddl.inlines_indexes(dialect):
            for index in ddl.indexes():
                if index.name is None:
                    continue
                steps.append(
                    (
                        cls.CREATE_INDEX,
                        cls._qualified({"table": table, "index": index.name}, schema),
                    )
                )
        if not ddl.inlines_comments(dialect):
            for statement in ddl.comments(dialect):
                steps.append(
                    (
                        cls.COMMENT_ON_COLUMN,
                        cls._qualified(
                            {"table": table, "column": statement.column}, schema
                        ),
                    )
                )
        return tuple(steps)

    @classmethod
    def drop_steps(cls, table: str, *, schema: Optional[str] = None) -> tuple:
        """``((path, params), ...)`` that remove *table*."""
        return ((cls.DROP_TABLE, cls._qualified({"table": table}, schema)),)

    @staticmethod
    def _qualified(params: dict, schema: Optional[str]) -> dict:
        """Add ``schema`` to *params* only when one was named."""
        if schema is None:
            return params
        return {**params, "schema": schema}


def create_schema(
    dialect: Any,
    schema: str,
    if_not_exists: bool = True,
) -> CreateSchemaStatement:
    """``CREATE SCHEMA IF NOT EXISTS <schema>`` for the deployment's namespace.

    Provisioning qualified tables into a schema has to create that namespace
    first: the first ``CREATE TABLE "app"."…"`` fails on a fresh database
    otherwise.  The definition lives here, once, so an application names a
    schema instead of writing the statement itself.

    The refusal is *eager*: a dialect without a schema namespace (SQLite,
    Firebird) raises here rather than when the statement is finally rendered,
    because the caller's mistake is the schema argument, not the rendering.

    Args:
        dialect: The backend dialect that renders the statement.
        schema: The namespace to create.
        if_not_exists: Emit ``IF NOT EXISTS`` (the default; provisioning is
            re-applied over live schemas).  A dialect that cannot spell the
            clause refuses when the statement is rendered.
    """
    name = getattr(dialect, "name", type(dialect).__name__)
    provides = getattr(dialect, "supports_create_schema", None)
    if not callable(provides) or not provides():
        raise UnsupportedFeatureError(
            name,
            "CREATE SCHEMA",
            suggestion=(
                f"{schema!r} cannot be created here: {name} has no schema "
                f"namespace. Leave the schema unqualified on this backend."
            ),
        )
    return CreateSchemaStatement(
        dialect, Schema(dialect, schema), if_not_exists=if_not_exists
    )


def create_table(
    dialect: Any,
    table: str,
    if_not_exists: bool = False,
    schema: Optional[str] = None,
) -> CreateTableStatement:
    """``CREATE TABLE`` for *table* on *dialect*.

    Declared indexes and comments are inlined when the dialect supports that;
    otherwise :func:`create_index` / :func:`comment_on_column` carry them.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name (see ``rhosocial.user._sources``).
        if_not_exists: Emit ``IF NOT EXISTS``.
        schema: Schema that qualifies the table **and every table its foreign
            keys reference**.  ``None`` leaves qualification to the model and
            the configured backend, which is the previous behaviour.
    """
    return ModelDDL(NamedStatements.source(table), schema=schema).create_table(
        dialect,
        if_not_exists=if_not_exists,
    )


def create_index(
    dialect: Any,
    table: str,
    index: str,
    if_not_exists: Optional[bool] = None,
    schema: Optional[str] = None,
) -> CreateIndexStatement:
    """``CREATE INDEX`` for the declared index *index* of *table*.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name.
        index: The declared index name (see the model's ``UseIndex`` markers).
        if_not_exists: Emit ``IF NOT EXISTS``.  ``None`` (the default) keeps
            whatever the index declaration carries -- today ``False``, so the
            rendered statement is unchanged for every existing caller --
            while ``True`` / ``False`` override it for this call.  A
            re-appliable provisioning plan asks for ``True`` here instead of
            editing the model's marker.
        schema: Schema that qualifies the table; ``None`` keeps the model's own
            resolution.
    """
    model = NamedStatements.source(table)
    for statement in ModelDDL(model, schema=schema).create_indexes(
        dialect, if_not_exists=if_not_exists
    ):
        if statement.index.name == index:
            return statement
    raise UnknownSource(f"{table}.{index} is not a declared index of that model")


def comment_on_column(
    dialect: Any,
    table: str,
    column: str,
    schema: Optional[str] = None,
) -> CommentOnStatement:
    """``COMMENT ON COLUMN`` for the declared comment of *table*.*column*.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name.
        column: Database column name (not the field name).
        schema: Schema that qualifies the table; ``None`` keeps the model's own
            resolution.
    """
    model = NamedStatements.source(table)
    for statement in ModelDDL(model, schema=schema).comments(dialect):
        if statement.column == column:
            return statement
    raise UnknownSource(f"{table}.{column} declares no column comment")


def drop_table(
    dialect: Any,
    table: str,
    if_exists: Optional[bool] = None,
    schema: Optional[str] = None,
) -> DropTableStatement:
    """``DROP TABLE`` for *table* on *dialect*.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name.
        if_exists: Emit ``IF EXISTS``; ``None`` asks the dialect whether it can.
        schema: Schema that qualifies the table; ``None`` keeps the model's own
            resolution.
    """
    return ModelDDL(NamedStatements.source(table), schema=schema).drop_table(
        dialect, if_exists=if_exists
    )
