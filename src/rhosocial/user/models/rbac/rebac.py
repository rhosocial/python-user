# src/rhosocial/user/models/rbac/rebac.py
"""Optional RBAC module: Zanzibar-style relation tuples (ReBAC).

Adopt-by-import:

    from rhosocial.user.models.rbac import rebac

Registering this module adds ``relation_tuples``. Tuple semantics:
``<resource_type>:<object_id>#relation@<subject_type>:<subject_id>`` — e.g.
``doc:42#viewer@user:7``. Complements role-based checks; either path
granting access is sufficient at the call site.
"""

from typing import ClassVar

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression.types import (
    VarCharType,
)
from rhosocial.activerecord.field import (
    DefaultTimestampMixin, CompositePKMixin,
)

from ..._sources import register_source

_TUPLE_FIELDS = ("resource_type", "object_id", "relation",
                 "subject_type", "subject_id")
_TUPLE_COLUMNS = ("resource_type", "object_id", "relation",
                  "subject_type", "subject_id")


@register_source("rbac")
class RelationTuple(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """Direct relation between a subject and an object."""
    @classmethod
    def table_name(cls):
        return "relation_tuples"

    @classmethod
    def primary_key(cls):
        return _TUPLE_FIELDS

    resource_type: Annotated[str, UseSqlType(VarCharType(length=64))]
    object_id: Annotated[str, UseSqlType(VarCharType(length=128))]
    relation: Annotated[str, UseSqlType(VarCharType(length=64))]
    subject_type: Annotated[str, UseSqlType(VarCharType(length=64))]
    subject_id: Annotated[str, UseSqlType(VarCharType(length=128))]

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncRelationTuple(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async relation tuple."""
    @classmethod
    def table_name(cls):
        return "relation_tuples"

    @classmethod
    def primary_key(cls):
        return _TUPLE_FIELDS

    resource_type: Annotated[str, UseSqlType(VarCharType(length=64))]
    object_id: Annotated[str, UseSqlType(VarCharType(length=128))]
    relation: Annotated[str, UseSqlType(VarCharType(length=64))]
    subject_type: Annotated[str, UseSqlType(VarCharType(length=64))]
    subject_id: Annotated[str, UseSqlType(VarCharType(length=128))]

    c: ClassVar[FieldProxy] = FieldProxy()
