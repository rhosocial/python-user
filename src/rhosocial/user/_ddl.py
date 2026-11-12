# src/rhosocial/user/_ddl.py
"""Schema foundation: table-builder registry + generic DDL engine.

Leaf module — imports nothing from sibling domains. Each capability domain
registers its own builders at import time (adopt-by-import semantics);
``create_all`` compiles exactly the registered set through the backend's own
dialect. No raw SQL is emitted anywhere; everything goes through the
expression system.

Builders and the helpers they use are dialect-first: since
``rhosocial-activerecord`` 1.0.0.dev30 every expression node carries the
dialect that will render it, so the same statement can be rebuilt per backend.
"""

from typing import Callable, Dict, List, Optional, Tuple

from rhosocial.activerecord.backend.expression import (
    ColumnConstraint,
    ColumnDefaultConstraint,
    ColumnDefinition,
    ColumnNotNullConstraint,
    ColumnPrimaryKeyConstraint,
    CreateTableStatement,
    DropTableStatement,
    TableConstraint,
    TablePrimaryKeyConstraint,
    TableUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.objects.relation import Table
from rhosocial.activerecord.backend.options import ExecutionOptions
from rhosocial.activerecord.backend.schema import StatementType

# name -> (domain, builder_fn(dialect, table_name) -> CreateTableStatement)
TABLE_BUILDERS: Dict[str, Tuple[str, Callable]] = {}


def register_table(name: str, domain: str):
    """Class-decorator style registrar for a table builder."""
    def deco(fn: Callable) -> Callable:
        TABLE_BUILDERS[name] = (domain, fn)
        return fn
    return deco


# --- shared column/table-constraint micro-helpers --------------------------

def pk(dialect, auto_increment: bool = True) -> List[ColumnConstraint]:
    """Inline primary key. Auto-increment by default; pass ``False`` when the
    application supplies the key (``user_infos.user_id`` mirrors ``users.id``)."""
    return [
        ColumnConstraint(
            dialect,
            branch=ColumnPrimaryKeyConstraint(
                dialect, is_auto_increment=auto_increment),
        )
    ]


def not_null(dialect) -> ColumnConstraint:
    return ColumnConstraint(dialect, branch=ColumnNotNullConstraint(dialect))


def default(dialect, value) -> ColumnConstraint:
    return ColumnConstraint(
        dialect, branch=ColumnDefaultConstraint(dialect, value)
    )


def composite_pk(dialect, *cols: str) -> TableConstraint:
    return TableConstraint(
        dialect, branch=TablePrimaryKeyConstraint(dialect, list(cols))
    )


def unique(dialect, *cols: str) -> TableConstraint:
    return TableConstraint(
        dialect, branch=TableUniqueConstraint(dialect, list(cols))
    )


def create_table(
    dialect,
    table_name: str,
    columns: List[ColumnDefinition],
    *,
    table_constraints: Optional[List[TableConstraint]] = None,
    if_not_exists: bool = False,
) -> CreateTableStatement:
    """Assemble a CREATE TABLE statement for *table_name* on *dialect*."""
    return CreateTableStatement(
        dialect=dialect,
        table=Table(dialect, table_name),
        columns=columns,
        table_constraints=table_constraints,
        if_not_exists=if_not_exists,
    )


# --- engine ----------------------------------------------------------------

def _ddl_options() -> ExecutionOptions:
    return ExecutionOptions(stmt_type=StatementType.DDL)


def create_all(
    backend, *, skip: Optional[List[str]] = None,
    extra_builders: Optional[Dict[str, Callable]] = None,
    on_exists: str = "error",
) -> Dict[str, List[str]]:
    """Create every registered table on `backend` via its own dialect (sync).

    Args:
        skip: table names to skip (e.g. ``["users"]`` when using a custom
              user model — provide its builder via ``extra_builders``).
        extra_builders: ``{table_name: builder_fn}`` for application-specific
              tables (e.g. a custom ``app_users`` table with extra columns).
        on_exists: ``"error"`` (default) fails on pre-existing tables;
              ``"skip"`` makes re-runs idempotent by skipping them (matched
              heuristically across backend error strings).

    Returns:
        ``{"created": [...], "skipped": [...]}`` report (deployment preflight).
    """
    skip_set = set(skip or [])
    dialect = backend.dialect
    opts = _ddl_options()
    seen = set()
    report: Dict[str, List[str]] = {"created": [], "skipped": []}
    targets: List[Tuple[str, Callable]] = [
        (name, builder) for name, (_, builder) in TABLE_BUILDERS.items()
        if name not in skip_set
    ]
    if extra_builders:
        targets.extend(
            (name, builder) for name, builder in extra_builders.items()
            if name not in skip_set)

    for table_name, builder in targets:
        if table_name in seen:
            continue
        seen.add(table_name)
        expr = builder(dialect, table_name)
        try:
            sql, params = expr.to_sql()
            backend.execute(sql, params, options=opts)
            report["created"].append(table_name)
        except Exception as exc:
            if on_exists == "skip" and "exist" in str(exc).lower():
                report["skipped"].append(table_name)
                continue
            raise RuntimeError(
                f"create table {table_name!r} failed: {exc}") from exc
    return report


def drop_all(backend, *, extra_tables: Optional[List[str]] = None) -> None:
    """Drop every registered table on `backend` (sync; ignore absent tables).

    Args:
        extra_tables: additional table names to drop (e.g. ``["app_users"]``).
    """
    dialect = backend.dialect
    # Not every dialect can spell ``DROP TABLE IF EXISTS`` (Firebird cannot);
    # asking for it there raises instead of dropping, which would leave tables
    # behind for the next create_all. Absent-table errors are swallowed below.
    if_exists = dialect.supports_if_exists_table()
    opts = _ddl_options()
    drop_order = list(reversed(list(TABLE_BUILDERS.keys())))
    if extra_tables:
        drop_order.extend(reversed(extra_tables))
    for table_name in drop_order:
        try:
            drop_expr = DropTableStatement(
                dialect, Table(dialect, table_name), if_exists=if_exists,
            )
            sql, params = drop_expr.to_sql()
            backend.execute(sql, params, options=opts)
        except Exception:
            pass


async def create_all_async(
    backend, *, skip: Optional[List[str]] = None,
    extra_builders: Optional[Dict[str, Callable]] = None,
    on_exists: str = "error",
) -> Dict[str, List[str]]:
    """Create every registered table on an async `backend` via its dialect."""
    skip_set = set(skip or [])
    dialect = backend.dialect
    opts = _ddl_options()
    seen = set()
    report: Dict[str, List[str]] = {"created": [], "skipped": []}
    targets: List[Tuple[str, Callable]] = [
        (name, builder) for name, (_, builder) in TABLE_BUILDERS.items()
        if name not in skip_set
    ]
    if extra_builders:
        targets.extend(
            (name, builder) for name, builder in extra_builders.items()
            if name not in skip_set)

    for table_name, builder in targets:
        if table_name in seen:
            continue
        seen.add(table_name)
        expr = builder(dialect, table_name)
        try:
            sql, params = expr.to_sql()
            await backend.execute(sql, params, options=opts)
            report["created"].append(table_name)
        except Exception as exc:
            if on_exists == "skip" and "exist" in str(exc).lower():
                report["skipped"].append(table_name)
                continue
            raise RuntimeError(f"create table {table_name!r} failed: "
                               f"{exc}") from exc
    return report


async def drop_all_async(
    backend, *, extra_tables: Optional[List[str]] = None,
) -> None:
    """Drop every registered table on an async `backend` (ignore absent)."""
    dialect = backend.dialect
    if_exists = dialect.supports_if_exists_table()
    opts = _ddl_options()
    drop_order = list(reversed(list(TABLE_BUILDERS.keys())))
    if extra_tables:
        drop_order.extend(reversed(extra_tables))
    for table_name in drop_order:
        try:
            drop_expr = DropTableStatement(
                dialect, Table(dialect, table_name), if_exists=if_exists,
            )
            sql, params = drop_expr.to_sql()
            await backend.execute(sql, params, options=opts)
        except Exception:
            pass


__all__ = [
    "TABLE_BUILDERS", "register_table",
    "pk", "not_null", "default", "composite_pk", "unique", "create_table",
    "create_all", "drop_all", "create_all_async", "drop_all_async",
]
