# src/rhosocial/user/models/rbac/audits.py
"""Optional RBAC module: permission decision log.

Adopt-by-import:

    from rhosocial.user.models.rbac import audits

Registering this module adds ``permission_audits``. The checker does not
write here by itself — applications wire ``PermissionChecker(on_decision=...)``
to persist decisions (allow/deny, reason, instance, attributes).
"""

from typing import ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import (
    UseSqlType,
)
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression.types import (
    BooleanType, IntegerType, TextType, VarCharType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from ..._sources import register_source


@register_source("rbac")
class PermissionAudit(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One row per permission decision (opt-in via checker auditor hook)."""
    @classmethod
    def table_name(cls):
        return "permission_audits"

    user_id: Annotated[Optional[int], UseSqlType(IntegerType())] = None
    action: Annotated[str, UseSqlType(VarCharType(length=64))]
    resource: Annotated[str, UseSqlType(VarCharType(length=128))]
    instance_id: Annotated[Optional[str], UseSqlType(TextType())] = None
    allowed: Annotated[bool, UseSqlType(BooleanType())]
    reason: Annotated[Optional[str], UseSqlType(TextType())] = None

    #: The decision outlives the account it was made about.
    __foreign_keys__ = {
        "user_id": ("users", "id", "set null"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncPermissionAudit(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async audit row for a permission decision."""
    @classmethod
    def table_name(cls):
        return "permission_audits"

    user_id: Annotated[Optional[int], UseSqlType(IntegerType())] = None
    action: Annotated[str, UseSqlType(VarCharType(length=64))]
    resource: Annotated[str, UseSqlType(VarCharType(length=128))]
    instance_id: Annotated[Optional[str], UseSqlType(TextType())] = None
    allowed: Annotated[bool, UseSqlType(BooleanType())]
    reason: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()
