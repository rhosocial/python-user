# src/rhosocial/user/schema.py
"""Schema orchestration for this library (an application-level example).

ActiveRecord itself does not organise a DDL process.  This module is user code:
it chooses which registered models to create, decides which objects are inlined
per backend, and executes the statements.  Applications are free to replace it
with their own process.
"""

from typing import Any, Dict, List, Optional, Sequence

from rhosocial.activerecord.backend.options import ExecutionOptions
from rhosocial.activerecord.backend.schema import StatementType
from rhosocial.activerecord.base.derivation import (
    build_comment_statements,
    build_create_index_statements,
    build_create_table_statement,
    build_drop_table_statement,
)

from ._sources import (
    SOURCES,
    all_sources,
    models_for_domain,
    register_source,
    sources_by_domain,
)


def _execution_options() -> ExecutionOptions:
    return ExecutionOptions(stmt_type=StatementType.DDL)


def _inline_indexes(backend) -> bool:
    return backend.dialect.supports_inline_index()


def _inline_comments(backend) -> bool:
    return backend.dialect.supports_table_comment()


def _if_exists(backend) -> bool:
    return backend.dialect.supports_if_exists_table()


def _create_model_statements(backend, model):
    """Every statement that creates *model*'s table and extras."""
    inline_indexes = _inline_indexes(backend)
    inline_comments = _inline_comments(backend)
    statements = [
        build_create_table_statement(
            model,
            backend.dialect,
            include_indexes=inline_indexes,
            include_comments=inline_comments,
        )
    ]
    if not inline_indexes:
        statements.extend(build_create_index_statements(model, backend.dialect))
    if not inline_comments:
        statements.extend(build_comment_statements(model, backend.dialect))
    return statements


def create_statements(backend, *, sources=None):
    """Return the CREATE statements for the selected sources.

    The list is exactly what ``create_all`` executes; migration functions
    feed it to ``ctx.apply`` so a dry run renders without writing.
    """
    models = list(sources) if sources is not None else all_sources()
    statements = []
    for model in models:
        statements.extend(_create_model_statements(backend, model))
    return statements


def drop_statements(backend, *, sources=None):
    """Return DROP TABLE statements, newest registration first."""
    models = list(sources) if sources is not None else all_sources()
    if_exists = _if_exists(backend)
    return [
        build_drop_table_statement(model, backend.dialect, if_exists=if_exists)
        for model in reversed(models)
    ]


def create_all(
    backend,
    *,
    sources: Optional[Sequence[Any]] = None,
    skip_existing: bool = False,
) -> Dict[str, List[str]]:
    """Create every registered table on *backend*.

    This is user-level orchestration. MySQL/MariaDB inline indexes and
    comments into CREATE TABLE; other backends execute them as separate
    statements. The registered models in this library declare neither, so in
    practice each table is one statement.
    """
    models = list(sources) if sources is not None else all_sources()
    options = _execution_options()
    report: Dict[str, List[str]] = {"created": [], "skipped": []}

    for model in models:
        try:
            for statement in _create_model_statements(backend, model):
                sql, params = statement.to_sql()
                backend.execute(sql, params, options=options)
        except Exception as exc:
            if skip_existing and "exist" in str(exc).lower():
                report["skipped"].append(model.table_name())
                continue
            raise
        report["created"].append(model.table_name())
    return report


def drop_all(
    backend,
    *,
    sources: Optional[Sequence[Any]] = None,
    ignore_missing: bool = True,
) -> None:
    """Drop every registered table, newest registration first."""
    models = list(sources) if sources is not None else all_sources()
    options = _execution_options()
    if_exists = _if_exists(backend)
    for model in reversed(models):
        statement = build_drop_table_statement(
            model, backend.dialect, if_exists=if_exists
        )
        try:
            sql, params = statement.to_sql()
            backend.execute(sql, params, options=options)
        except Exception:
            if not ignore_missing:
                raise


async def create_all_async(
    backend,
    *,
    sources: Optional[Sequence[Any]] = None,
    skip_existing: bool = False,
) -> Dict[str, List[str]]:
    """Asynchronous counterpart of :func:`create_all`."""
    models = list(sources) if sources is not None else all_sources()
    options = _execution_options()
    report: Dict[str, List[str]] = {"created": [], "skipped": []}

    for model in models:
        try:
            for statement in _create_model_statements(backend, model):
                sql, params = statement.to_sql()
                await backend.execute(sql, params, options=options)
        except Exception as exc:
            if skip_existing and "exist" in str(exc).lower():
                report["skipped"].append(model.table_name())
                continue
            raise
        report["created"].append(model.table_name())
    return report


async def drop_all_async(
    backend,
    *,
    sources: Optional[Sequence[Any]] = None,
    ignore_missing: bool = True,
) -> None:
    """Asynchronous counterpart of :func:`drop_all`."""
    models = list(sources) if sources is not None else all_sources()
    options = _execution_options()
    if_exists = _if_exists(backend)
    for model in reversed(models):
        statement = build_drop_table_statement(
            model, backend.dialect, if_exists=if_exists
        )
        try:
            sql, params = statement.to_sql()
            await backend.execute(sql, params, options=options)
        except Exception:
            if not ignore_missing:
                raise


def registered_domains() -> Dict[str, List[str]]:
    """Return ``{domain: [table, ...]}`` over the current registrations."""
    return sources_by_domain()


__all__ = [
    "SOURCES",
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
