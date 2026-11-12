# src/rhosocial/user/identity/models.py
"""User — the minimal identity row.

One row per user: an id and timestamps. Attributes such as username, email,
display name and status live in the optional example profile
(:mod:`rhosocial.user.identity.profile`).
"""

from typing import ClassVar, Optional

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TimestampType,
)

from .._ddl import create_table, register_table, pk


class User(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """A person. Carries nothing but identity and timestamps."""
    @classmethod
    def table_name(cls):
        return "users"

    id: Optional[int] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUser(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`User`."""
    @classmethod
    def table_name(cls):
        return "users"

    id: Optional[int] = None

    c: ClassVar[FieldProxy] = FieldProxy()


# --- DDL ----------------------------------------------------------------------

@register_table("users", "identity")
def create_users_table(dialect, table_name: str = "users"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "id", IntegerType(dialect),
                         constraints=pk(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ])
