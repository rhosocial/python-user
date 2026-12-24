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
without executing.  Note that the *shared* ``named-expression`` command refuses
expressions that are not ``Executable`` (a framework DDL statement does not
declare ``statement_type`` at this version), so a full schema is applied through
``named-migration`` — see :mod:`rhosocial.user.ddl.migrations` — or through
``resolve_named_expression`` in-process.  Both use the same functions below.

The model modules are imported inside the functions so that importing this
module registers nothing: which tables exist stays decided by whoever imports
the capability modules, exactly as for :data:`rhosocial.user._sources.SOURCES`.
"""

from __future__ import annotations

from typing import Any, Optional

from rhosocial.activerecord.backend.expression.statements import (
    CommentOnStatement,
    CreateIndexStatement,
    CreateTableStatement,
    DropTableStatement,
)

from .._ddl import ModelDDL
from .._sources import SOURCES

__all__ = [
    "create_index",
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
    def create_steps(cls, table: str, dialect: Any) -> tuple:
        """``((path, params), ...)`` that create *table* on *dialect*.

        The table statement inlines indexes and comments when the dialect
        supports that; otherwise the separate statements follow it, in the
        same order a reader of the declaration expects.
        """
        ddl = ModelDDL(cls.source(table))
        steps = [(cls.CREATE_TABLE, {"table": table})]
        if not ddl.inlines_indexes(dialect):
            for index in ddl.indexes():
                if index.name is None:
                    continue
                steps.append((cls.CREATE_INDEX, {"table": table, "index": index.name}))
        if not ddl.inlines_comments(dialect):
            for statement in ddl.comments(dialect):
                steps.append(
                    (cls.COMMENT_ON_COLUMN, {"table": table, "column": statement.column})
                )
        return tuple(steps)

    @classmethod
    def drop_steps(cls, table: str) -> tuple:
        """``((path, params), ...)`` that remove *table*."""
        return ((cls.DROP_TABLE, {"table": table}),)


def create_table(dialect: Any, table: str, if_not_exists: bool = False) -> CreateTableStatement:
    """``CREATE TABLE`` for *table* on *dialect*.

    Declared indexes and comments are inlined when the dialect supports that;
    otherwise :func:`create_index` / :func:`comment_on_column` carry them.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name (see ``rhosocial.user._sources``).
        if_not_exists: Emit ``IF NOT EXISTS``.
    """
    return ModelDDL(NamedStatements.source(table)).create_table(
        dialect,
        if_not_exists=if_not_exists,
    )


def create_index(dialect: Any, table: str, index: str) -> CreateIndexStatement:
    """``CREATE INDEX`` for the declared index *index* of *table*.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name.
        index: The declared index name (see the model's ``UseIndex`` markers).
    """
    model = NamedStatements.source(table)
    for statement in ModelDDL(model).create_indexes(dialect):
        if statement.index.name == index:
            return statement
    raise UnknownSource(f"{table}.{index} is not a declared index of that model")


def comment_on_column(dialect: Any, table: str, column: str) -> CommentOnStatement:
    """``COMMENT ON COLUMN`` for the declared comment of *table*.*column*.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name.
        column: Database column name (not the field name).
    """
    model = NamedStatements.source(table)
    for statement in ModelDDL(model).comments(dialect):
        if statement.column == column:
            return statement
    raise UnknownSource(f"{table}.{column} declares no column comment")


def drop_table(
    dialect: Any,
    table: str,
    if_exists: Optional[bool] = None,
) -> DropTableStatement:
    """``DROP TABLE`` for *table* on *dialect*.

    Args:
        dialect: The backend dialect that renders the statement.
        table: Registered table name.
        if_exists: Emit ``IF EXISTS``; ``None`` asks the dialect whether it can.
    """
    return ModelDDL(NamedStatements.source(table)).drop_table(dialect, if_exists=if_exists)
