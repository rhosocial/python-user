# src/rhosocial/user/schema.py
"""Programmatic application of this library's DDL named queries.

The schema itself is defined once, in :mod:`rhosocial.user.ddl.queries`: named
queries that take a dialect and return that backend's typed statements.  This
module is the in-process caller of those same queries — the path a test, a
migration function, or an application that already holds a backend uses:

    resolve_named_expression(path, backend.dialect, params)
        → statement
        → backend.execute(sql, params, options=DDL)

Deployments do not need this module: the backend CLI applies the identical
definitions through ``named-migration`` (see
:mod:`rhosocial.user.ddl.migrations`).

Each backend belongs to exactly one rail, and this module never mixes them: the
synchronous entry points (``create_all``, ``drop_all``, ``create_schema``,
``StatementPlan.apply``) refuse an asynchronous backend, and the ``*_async``
counterparts refuse a synchronous one.  A backend whose ``execute`` is a
coroutine and is handed to the synchronous path would produce a coroutine
nobody awaits — no statement runs, and only a ``RuntimeWarning`` reports it —
so the refusal replaces that silence.

A ``schema`` argument creates the namespace first (the
``rhosocial.user.ddl.queries.create_schema`` named query) and then qualifies
every table; a dialect without a schema namespace refuses instead of rendering
SQL the engine cannot run.
"""

from __future__ import annotations

import inspect
from typing import Any, Dict, List, Optional, Sequence

from rhosocial.activerecord.backend.base import AsyncStorageBackend
from rhosocial.activerecord.backend.named_expression import resolve_named_expression
from rhosocial.activerecord.backend.options import ExecutionOptions
from rhosocial.activerecord.backend.schema import StatementType

from ._sources import (
    SOURCES,
    all_sources,
    models_for_domain,
    register_source,
    sources_by_domain,
)
from .ddl.queries import NamedStatements

__all__ = [
    "SOURCES",
    "BackendTrack",
    "BackendTrackError",
    "StatementPlan",
    "all_sources",
    "sources_by_domain",
    "models_for_domain",
    "register_source",
    "registered_domains",
    "create_statements",
    "drop_statements",
    "create_schema",
    "create_schema_async",
    "create_all",
    "drop_all",
    "create_all_async",
    "drop_all_async",
]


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


def create_schema(
    backend: Any,
    schema: str,
    *,
    if_not_exists: bool = True,
) -> None:
    """Create the namespace a qualified schema needs, on a sync backend.

    One entry point for applications that provision into a schema and would
    otherwise hand-write ``CREATE SCHEMA IF NOT EXISTS``.  The statement itself
    is the ``rhosocial.user.ddl.queries.create_schema`` named query, so the
    backend CLI can apply the identical definition; dialects without a schema
    namespace refuse (see that query).

    This does not create any table.  Use ``create_all(..., schema=…)`` when
    the namespace and the tables belong to the same deployment step.
    """
    BackendTrack.require_sync(backend, name="create_schema", alternative="create_schema_async")
    plan = StatementPlan(backend)
    plan.apply([plan.create_schema(schema, if_not_exists=if_not_exists)])


async def create_schema_async(
    backend: Any,
    schema: str,
    *,
    if_not_exists: bool = True,
) -> None:
    """Asynchronous counterpart of :func:`create_schema`."""
    BackendTrack.require_async(backend, name="create_schema_async", alternative="create_schema")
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
