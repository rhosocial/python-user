# src/rhosocial/user/models/impl/postgres/schema.py
"""This library's schema, for the one supported vendor backend.

PostgreSQL is the only backend this release supports, so the schema lives here
— one vendor directory, and a second vendor would be a sibling package.  The
module holds both halves of the schema and they are the same definition seen
twice:

* the **named queries** — one function per statement kind, each taking the
  dialect of the backend that will render the statement and returning one typed
  DDL statement built on that dialect (:class:`~rhosocial.user.models.impl.postgres.ddl.ModelDDL`).
  The table (and index or column) is named by a parameter, so the whole schema
  has a single definition that any backend can render.  Invoke them through the
  backend CLI, for example::

      python -m rhosocial.activerecord.backend.impl.postgres named-expression \\
          rhosocial.user.models.impl.postgres.schema.create_table \\
          --named-connection connections.production --param table=users

  ``--list`` and ``--describe`` work without a database; ``--dry-run`` renders
  without executing.  The shared ``named-expression`` command runs any
  expression that implements ``Executable``, and a DDL statement declares
  ``statement_type`` (``StatementType.DDL``), so a single definition can be
  applied or previewed on its own.  A whole schema still goes through
  ``named-migration`` — see :mod:`rhosocial.user.models.impl.postgres.migration`
  — or through ``resolve_named_expression`` in-process.  All three use the same
  functions below.

* the **in-process caller** of those same queries — the path a test, a
  migration function, or an application that already holds a backend uses:

      resolve_named_expression(path, backend.dialect, params)
          → statement
          → backend.execute(sql, params, options=DDL)

  Deployments do not need the second half: the backend CLI applies the
  identical definitions through ``named-migration``.

Every statement query takes ``schema`` (default ``None``): naming one qualifies
the table **and every table its foreign keys reference**, so a deployment does
not depend on the connection's ``search_path`` and cannot bind a reference to
a table in another schema.  ``None`` keeps the previous, unqualified output.
``create_schema`` is the one query without a source table: it creates the
namespace the qualified statements live in, which is the step a fresh database
needs before the first ``CREATE TABLE "app"."…"``.  A dialect with no schema
namespace (SQLite, Firebird) refuses it here, before anything renders.

Each backend belongs to exactly one rail, and the in-process half never mixes
them: the synchronous entry points (``create_all``, ``drop_all``,
``create_namespace``, ``StatementPlan.apply``) refuse an asynchronous backend,
and the ``*_async`` counterparts refuse a synchronous one.  A backend whose
``execute`` is a coroutine and is handed to the synchronous path would produce
a coroutine nobody awaits — no statement runs, and only a ``RuntimeWarning``
reports it — so the refusal replaces that silence.

The model modules are imported inside the functions so that importing this
module registers nothing: which tables exist stays decided by whoever imports
the capability modules, exactly as for :data:`rhosocial.user._sources.SOURCES`.
"""

from __future__ import annotations

import inspect
from typing import Any, Dict, List, Optional, Sequence

from rhosocial.activerecord.backend.base import AsyncStorageBackend
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression.objects import Schema
from rhosocial.activerecord.backend.expression.statements import (
    CommentOnStatement,
    CreateIndexStatement,
    CreateSchemaStatement,
    CreateTableStatement,
    DropTableStatement,
)
from rhosocial.activerecord.backend.named_expression import resolve_named_expression
from rhosocial.activerecord.backend.options import ExecutionOptions
from rhosocial.activerecord.backend.schema import StatementType

from ...._sources import (
    SOURCES,
    all_sources,
    models_for_domain,
    register_source,
    sources_by_domain,
)
from .ddl import ModelDDL

__all__ = [
    "SOURCES",
    "BackendTrack",
    "BackendTrackError",
    "NamedStatements",
    "StatementPlan",
    "UnknownSource",
    "all_sources",
    "comment_on_column",
    "create_all",
    "create_all_async",
    "create_index",
    "create_namespace",
    "create_namespace_async",
    "create_schema",
    "create_statements",
    "create_table",
    "drop_all",
    "drop_all_async",
    "drop_statements",
    "drop_table",
    "models_for_domain",
    "register_source",
    "registered_domains",
    "sources_by_domain",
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


class BackendTrackError(RuntimeError):
    """A DDL application ran on the wrong backend rail.

    A backend declares exactly one rail: the synchronous ``StorageBackend`` or
    the asynchronous ``AsyncStorageBackend``.  Calling the sync entry point
    with an async backend is not a slow path — it produces a coroutine nobody
    awaits, so nothing is written and only a ``RuntimeWarning`` says so.  The
    error is raised up front instead, naming the entry point that belongs to
    the backend in hand.
    """


class BackendTrack:
    """Which rail a backend belongs to: ``"sync"`` or ``"async"``.

    Two probes, both cheap and neither requiring a connection: a backend
    whose ``execute`` is a coroutine function is asynchronous (that covers a
    wrapper around one as well), and an ``AsyncStorageBackend`` instance is
    asynchronous even if a subclass somehow exposes a plain callable.  Every
    other backend is synchronous.

    :meth:`require_sync` / :meth:`require_async` turn that answer into the
    refusal: an entry point named on the wrong rail raises, and the message
    names the entry point that belongs to the backend in hand.
    """

    SYNC = "sync"
    ASYNC = "async"

    @classmethod
    def of(cls, backend: Any) -> str:
        """The rail *backend* runs on."""
        execute = getattr(backend, "execute", None)
        if execute is not None and inspect.iscoroutinefunction(execute):
            return cls.ASYNC
        if isinstance(backend, AsyncStorageBackend):
            return cls.ASYNC
        return cls.SYNC

    @classmethod
    def require_sync(cls, backend: Any, *, name: str, alternative: str) -> None:
        """Refuse unless *backend* is synchronous; *name* is the caller."""
        if cls.of(backend) == cls.ASYNC:
            raise BackendTrackError(
                f"{name}() was given an asynchronous backend; the coroutine "
                f"would never be awaited and no statement would run. "
                f"Use {alternative}() for this backend."
            )

    @classmethod
    def require_async(cls, backend: Any, *, name: str, alternative: str) -> None:
        """Refuse unless *backend* is asynchronous; *name* is the caller."""
        if cls.of(backend) == cls.SYNC:
            raise BackendTrackError(
                f"{name}() was given a synchronous backend; awaiting it would "
                f"fail without running a statement. Use {alternative}() for "
                f"this backend."
            )


class StatementPlan:
    """Resolve a model set's named queries on one backend's dialect.

    The resolver path (module, attribute, parameters) is what the backend CLI
    would execute, so a test here exercises exactly what a deployment runs.
    Applying is rail-checked: :meth:`apply` refuses an async backend and
    :meth:`apply_async` refuses a sync one, so neither can silently no-op.
    """

    def __init__(self, backend: Any) -> None:
        self.backend = backend

    @property
    def dialect(self) -> Any:
        return self.backend.dialect

    @property
    def track(self) -> str:
        """The rail this plan's backend runs on."""
        return BackendTrack.of(self.backend)

    def create_schema(self, schema: str, *, if_not_exists: bool = True) -> Any:
        """The ``CREATE SCHEMA`` statement for *schema* on this backend."""
        return self.resolve(
            NamedStatements.CREATE_SCHEMA,
            {"schema": schema, "if_not_exists": if_not_exists},
        )

    def create(
        self, models: Sequence[Any], *, schema: Optional[str] = None
    ) -> List[Any]:
        """Create statements for *models*, table first then its extras."""
        statements: List[Any] = []
        for model in models:
            for path, params in NamedStatements.create_steps(
                model.table_name(), self.dialect, schema=schema
            ):
                statements.append(self.resolve(path, params))
        return statements

    def drop(self, models: Sequence[Any], *, schema: Optional[str] = None) -> List[Any]:
        """Drop statements for *models*, newest registration first."""
        statements: List[Any] = []
        for model in reversed(list(models)):
            for path, params in NamedStatements.drop_steps(
                model.table_name(), schema=schema
            ):
                statements.append(self.resolve(path, params))
        return statements

    def resolve(self, path: str, params: Dict[str, Any]) -> Any:
        """One named query's expression, built on this backend's dialect."""
        return resolve_named_expression(path, self.dialect, params)

    def apply(self, statements: Sequence[Any]) -> None:
        """Execute rendered DDL statements on a *synchronous* backend."""
        self._require_sync("apply", "apply_async")
        options = ExecutionOptions(stmt_type=StatementType.DDL)
        for statement in statements:
            sql, params = statement.to_sql()
            self.backend.execute(sql, params, options=options)

    async def apply_async(self, statements: Sequence[Any]) -> None:
        """Asynchronous counterpart of :meth:`apply`."""
        self._require_async("apply_async", "apply")
        options = ExecutionOptions(stmt_type=StatementType.DDL)
        for statement in statements:
            sql, params = statement.to_sql()
            await self.backend.execute(sql, params, options=options)

    def _require_sync(self, name: str, async_name: str) -> None:
        """Refuse an asynchronous backend on the synchronous entry point."""
        BackendTrack.require_sync(self.backend, name=name, alternative=async_name)

    def _require_async(self, name: str, sync_name: str) -> None:
        """Refuse a synchronous backend on the asynchronous entry point."""
        BackendTrack.require_async(self.backend, name=name, alternative=sync_name)


def _models(sources: Optional[Sequence[Any]]) -> List[Any]:
    return list(sources) if sources is not None else all_sources()


def create_statements(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    schema: Optional[str] = None,
) -> List[Any]:
    """Return the CREATE statements for the selected sources.

    The list is exactly what ``create_all`` executes; migration functions feed
    it to ``ctx.apply`` so a dry run renders without writing.  When a
    ``schema`` is named, the namespace is created first — the list then starts
    with ``CREATE SCHEMA IF NOT EXISTS`` — and every table is qualified with it.
    """
    plan = StatementPlan(backend)
    models = _models(sources)
    statements: List[Any] = []
    if schema is not None:
        statements.append(plan.create_schema(schema))
    statements.extend(plan.create(models, schema=schema))
    return statements


def drop_statements(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    schema: Optional[str] = None,
) -> List[Any]:
    """Return DROP TABLE statements, newest registration first.

    ``schema`` qualifies the tables; the namespace itself is never dropped.
    """
    return StatementPlan(backend).drop(_models(sources), schema=schema)


def create_namespace(
    backend: Any,
    schema: str,
    *,
    if_not_exists: bool = True,
) -> None:
    """Create the namespace a qualified schema needs, on a sync backend.

    One entry point for applications that provision into a schema and would
    otherwise hand-write ``CREATE SCHEMA IF NOT EXISTS``.  The statement itself
    is the ``…schema.create_schema`` named query, so the backend CLI can apply
    the identical definition; dialects without a schema namespace refuse (see
    that query).  It is named apart from the query because both live in this
    module: the query renders a statement, this one applies it.

    This does not create any table.  Use ``create_all(..., schema=…)`` when
    the namespace and the tables belong to the same deployment step.
    """
    BackendTrack.require_sync(
        backend, name="create_namespace", alternative="create_namespace_async"
    )
    plan = StatementPlan(backend)
    plan.apply([plan.create_schema(schema, if_not_exists=if_not_exists)])


async def create_namespace_async(
    backend: Any,
    schema: str,
    *,
    if_not_exists: bool = True,
) -> None:
    """Asynchronous counterpart of :func:`create_namespace`."""
    BackendTrack.require_async(
        backend, name="create_namespace_async", alternative="create_namespace"
    )
    plan = StatementPlan(backend)
    await plan.apply_async([plan.create_schema(schema, if_not_exists=if_not_exists)])


def create_all(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    skip_existing: bool = False,
    schema: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Create every selected table on *backend*.

    This is the in-process caller of the named queries; ``skip_existing``
    ignores a table that is already there (a redeploy over a live schema).
    Multi-backend capability differences are answered by each dialect inside
    the named queries, not here.

    ``schema`` names the namespace to provision into: it is created first
    (``CREATE SCHEMA IF NOT EXISTS``) and then qualifies every table and every
    table its foreign keys reference.  ``None`` (the default) keeps the
    previous, unqualified behaviour, and the returned report then has no
    ``schema`` entry.  An asynchronous backend is refused — call
    :func:`create_all_async` instead.
    """
    BackendTrack.require_sync(backend, name="create_all", alternative="create_all_async")
    plan = StatementPlan(backend)
    models = _models(sources)
    report: Dict[str, List[str]] = {"created": [], "skipped": []}
    if schema is not None:
        plan.apply([plan.create_schema(schema)])
        report["schema"] = [schema]
    for model in models:
        try:
            plan.apply(plan.create([model], schema=schema))
        except Exception as exc:
            if skip_existing and "exist" in str(exc).lower():
                report["skipped"].append(model.table_name())
                continue
            raise
        report["created"].append(model.table_name())
    return report


def drop_all(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    ignore_missing: bool = True,
    schema: Optional[str] = None,
) -> None:
    """Drop every selected table, newest registration first."""
    BackendTrack.require_sync(backend, name="drop_all", alternative="drop_all_async")
    plan = StatementPlan(backend)
    for model in reversed(_models(sources)):
        try:
            plan.apply(plan.drop([model], schema=schema))
        except Exception:
            if not ignore_missing:
                raise


async def create_all_async(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    skip_existing: bool = False,
    schema: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Asynchronous counterpart of :func:`create_all`."""
    BackendTrack.require_async(backend, name="create_all_async", alternative="create_all")
    plan = StatementPlan(backend)
    models = _models(sources)
    report: Dict[str, List[str]] = {"created": [], "skipped": []}
    if schema is not None:
        await plan.apply_async([plan.create_schema(schema)])
        report["schema"] = [schema]
    for model in models:
        try:
            await plan.apply_async(plan.create([model], schema=schema))
        except Exception as exc:
            if skip_existing and "exist" in str(exc).lower():
                report["skipped"].append(model.table_name())
                continue
            raise
        report["created"].append(model.table_name())
    return report


async def drop_all_async(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    ignore_missing: bool = True,
    schema: Optional[str] = None,
) -> None:
    """Asynchronous counterpart of :func:`drop_all`."""
    BackendTrack.require_async(backend, name="drop_all_async", alternative="drop_all")
    plan = StatementPlan(backend)
    for model in reversed(_models(sources)):
        try:
            await plan.apply_async(plan.drop([model], schema=schema))
        except Exception:
            if not ignore_missing:
                raise


def registered_domains() -> Dict[str, List[str]]:
    """Return ``{domain: [table, ...]}`` over the current registrations."""
    return sources_by_domain()
