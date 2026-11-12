# src/rhosocial/user/rbac/rebac.py
"""Optional RBAC module: Zanzibar-style relation tuples (ReBAC).

Adopt-by-import:

    from rhosocial.user.rbac import rebac

Registering this module adds ``relation_tuples``. Tuple semantics:
``<resource_type>:<object_id>#relation@<subject_type>:<subject_id>`` — e.g.
``doc:42#viewer@user:7``. Complements role-based checks; either path
granting access is sufficient at the call site.
"""

from typing import ClassVar

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    TimestampType, VarCharType,
)
from rhosocial.activerecord.field import (
    DefaultTimestampMixin, CompositePKMixin,
)

from .._ddl import create_table, register_table, not_null, composite_pk

_TUPLE_FIELDS = ("resource_type", "object_id", "relation",
                 "subject_type", "subject_id")
_TUPLE_COLUMNS = ("resource_type", "object_id", "relation",
                  "subject_type", "subject_id")


class RelationTuple(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """Direct relation between a subject and an object."""
    @classmethod
    def table_name(cls):
        return "relation_tuples"

    @classmethod
    def primary_key(cls):
        return _TUPLE_FIELDS

    resource_type: str
    object_id: str
    relation: str
    subject_type: str
    subject_id: str

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncRelationTuple(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async relation tuple."""
    @classmethod
    def table_name(cls):
        return "relation_tuples"

    @classmethod
    def primary_key(cls):
        return _TUPLE_FIELDS

    resource_type: str
    object_id: str
    relation: str
    subject_type: str
    subject_id: str

    c: ClassVar[FieldProxy] = FieldProxy()


@register_table("relation_tuples", "rbac")
def create_relation_tuples_table(dialect,
                                 table_name: str = "relation_tuples"):
    # The five tuple columns form the primary key, so they are bounded
    # VARCHARs rather than Text: MySQL/MariaDB refuse TEXT in a key without
    # a prefix length, SQL Server refuses NVARCHAR(MAX), and Firebird refuses
    # a BLOB -- all of which left this table uncreatable on those backends.
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "resource_type", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "object_id", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "relation", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "subject_type", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "subject_id", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[
        composite_pk(dialect, *_TUPLE_COLUMNS),
    ])
