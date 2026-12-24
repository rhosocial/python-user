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
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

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
    "StatementPlan",
    "all_sources",
    "sources_by_domain",
    "models_for_domain",
    "register_source",
    "registered_domains",
    "create_statements",
    "drop_statements",
    "create_all",
    "drop_all",
    "create_all_async",
    "drop_all_async",
]


class StatementPlan:
    """Resolve a model set's named queries on one backend's dialect.

    The resolver path (module, attribute, parameters) is what the backend CLI
    would execute, so a test here exercises exactly what a deployment runs.
    """

    def __init__(self, backend: Any) -> None:
        self.backend = backend

    @property
    def dialect(self) -> Any:
        return self.backend.dialect

    def create(self, models: Sequence[Any]) -> List[Any]:
        """Create statements for *models*, table first then its extras."""
        statements: List[Any] = []
        for model in models:
            for path, params in NamedStatements.create_steps(model.table_name(), self.dialect):
                statements.append(self.resolve(path, params))
        return statements

    def drop(self, models: Sequence[Any]) -> List[Any]:
        """Drop statements for *models*, newest registration first."""
        statements: List[Any] = []
        for model in reversed(list(models)):
            for path, params in NamedStatements.drop_steps(model.table_name()):
                statements.append(self.resolve(path, params))
        return statements

    def resolve(self, path: str, params: Dict[str, Any]) -> Any:
        """One named query's expression, built on this backend's dialect."""
        return resolve_named_expression(path, self.dialect, params)

    def apply(self, statements: Sequence[Any]) -> None:
        """Execute rendered DDL statements on the backend."""
        options = ExecutionOptions(stmt_type=StatementType.DDL)
        for statement in statements:
            sql, params = statement.to_sql()
            self.backend.execute(sql, params, options=options)

    async def apply_async(self, statements: Sequence[Any]) -> None:
        """Asynchronous counterpart of :meth:`apply`."""
        options = ExecutionOptions(stmt_type=StatementType.DDL)
        for statement in statements:
            sql, params = statement.to_sql()
            await self.backend.execute(sql, params, options=options)


def _models(sources: Optional[Sequence[Any]]) -> List[Any]:
    return list(sources) if sources is not None else all_sources()


def create_statements(backend: Any, *, sources: Optional[Sequence[Any]] = None) -> List[Any]:
    """Return the CREATE statements for the selected sources.

    The list is exactly what ``create_all`` executes; migration functions feed
    it to ``ctx.apply`` so a dry run renders without writing.
    """
    return StatementPlan(backend).create(_models(sources))


def drop_statements(backend: Any, *, sources: Optional[Sequence[Any]] = None) -> List[Any]:
    """Return DROP TABLE statements, newest registration first."""
    return StatementPlan(backend).drop(_models(sources))


def create_all(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    skip_existing: bool = False,
) -> Dict[str, List[str]]:
    """Create every selected table on *backend*.

    This is the in-process caller of the named queries; ``skip_existing``
    ignores a table that is already there (a redeploy over a live schema).
    Multi-backend capability differences are answered by each dialect inside
    the named queries, not here.
    """
    plan = StatementPlan(backend)
    models = _models(sources)
    report: Dict[str, List[str]] = {"created": [], "skipped": []}
    for model in models:
        try:
            plan.apply(plan.create([model]))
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
) -> None:
    """Drop every selected table, newest registration first."""
    plan = StatementPlan(backend)
    for model in reversed(_models(sources)):
        try:
            plan.apply(plan.drop([model]))
        except Exception:
            if not ignore_missing:
                raise


async def create_all_async(
    backend: Any,
    *,
    sources: Optional[Sequence[Any]] = None,
    skip_existing: bool = False,
) -> Dict[str, List[str]]:
    """Asynchronous counterpart of :func:`create_all`."""
    plan = StatementPlan(backend)
    models = _models(sources)
    report: Dict[str, List[str]] = {"created": [], "skipped": []}
    for model in models:
        try:
            await plan.apply_async(plan.create([model]))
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
) -> None:
    """Asynchronous counterpart of :func:`drop_all`."""
    plan = StatementPlan(backend)
    for model in reversed(_models(sources)):
        try:
            await plan.apply_async(plan.drop([model]))
        except Exception:
            if not ignore_missing:
                raise


def registered_domains() -> Dict[str, List[str]]:
    """Return ``{domain: [table, ...]}`` over the current registrations."""
    return sources_by_domain()
