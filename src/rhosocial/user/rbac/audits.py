# src/rhosocial/user/rbac/audits.py
"""Optional RBAC module: permission decision log.

Adopt-by-import:

    from rhosocial.user.rbac import audits

Registering this module adds ``permission_audits``. The checker does not
write here by itself — applications wire ``PermissionChecker(on_decision=...)``
to persist decisions (allow/deny, reason, instance, attributes).
"""

from typing import ClassVar, Optional

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    BooleanType, IntegerType, TextType, TimestampType, VarCharType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from .._ddl import create_table, register_table, pk, not_null


class PermissionAudit(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One row per permission decision (opt-in via checker auditor hook)."""
    @classmethod
    def table_name(cls):
        return "permission_audits"

    id: Optional[int] = None
    user_id: Optional[int] = None
    action: str
    resource: str
    instance_id: Optional[str] = None
    allowed: bool
    reason: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncPermissionAudit(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async audit row for a permission decision."""
    @classmethod
    def table_name(cls):
        return "permission_audits"

    id: Optional[int] = None
    user_id: Optional[int] = None
    action: str
    resource: str
    instance_id: Optional[str] = None
    allowed: bool
    reason: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()


@register_table("permission_audits", "rbac")
def create_permission_audits_table(dialect,
                                   table_name: str = "permission_audits"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "id", IntegerType(dialect),
                         constraints=pk(dialect)),
        ColumnDefinition(dialect, "user_id", IntegerType(dialect)),
        ColumnDefinition(dialect, "action", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "resource", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "instance_id", TextType(dialect)),
        ColumnDefinition(dialect, "allowed", BooleanType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "reason", TextType(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ])
