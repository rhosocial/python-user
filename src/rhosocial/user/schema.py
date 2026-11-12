# src/rhosocial/user/schema.py
"""Public schema aggregation entry point.

`create_all(backend)` / `drop_all(backend)` compile CREATE/DROP TABLE
expressions through the backend's own dialect for every *registered* table.
A module registers its tables when imported; `create_all` builds exactly the
registered set.
"""

from ._ddl import (
    TABLE_BUILDERS,
    register_table,
    pk, not_null, default, composite_pk, unique, create_table,
    create_all, drop_all, create_all_async, drop_all_async,
)

__all__ = [
    "TABLE_BUILDERS", "register_table",
    "pk", "not_null", "default", "composite_pk", "unique", "create_table",
    "create_all", "drop_all", "create_all_async", "drop_all_async",
    "registered_domains",
    # NOTE: TABLE_EXPRESSIONS / CREATE_ORDER are lazy PEP 562 attributes.
]


def __getattr__(name):
    # PEP 562 lazy attributes so views always reflect current registrations.
    if name == "TABLE_EXPRESSIONS":
        return {table: builder
                for table, (_, builder) in TABLE_BUILDERS.items()}
    if name == "CREATE_ORDER":
        return list(TABLE_BUILDERS.keys())
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def registered_domains() -> dict:
    """Return ``{domain: [table, ...]}`` over the current registrations."""
    out: dict = {}
    for table, (domain, _) in TABLE_BUILDERS.items():
        out.setdefault(domain, []).append(table)
    return out
