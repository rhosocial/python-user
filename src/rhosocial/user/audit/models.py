# src/rhosocial/user/audit/models.py
"""Append-only audit log.

One row per recorded change. Rows are never updated or deleted by the
framework. ``before``/``after`` are TEXT-serialised JSON so every backend
(including Firebird, which lacks a native JSON type) stores them uniformly.
"""

import json
from datetime import datetime, timezone
from typing import Any, ClassVar, Optional

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, TimestampType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from .._ddl import create_table, register_table, pk, not_null


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AuditLog(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Immutable audit row for one entity change."""
    @classmethod
    def table_name(cls):
        return "audit_log"

    id: Optional[int] = None
    entity_type: str                     # e.g. 'user' | 'credential'
    entity_id: str                       # stringified PK of the entity
    action: str                          # e.g. 'created' | 'updated' |
                                         # 'deleted' | 'password.rotated'
    before_json: Optional[str] = None
    after_json: Optional[str] = None
    actor_user_id: Optional[int] = None  # who performed the change
    occurred_at: datetime

    c: ClassVar[FieldProxy] = FieldProxy()

    @staticmethod
    def dumps(value: Optional[Any]) -> Optional[str]:
        """JSON-encode *value* for before/after columns (None passthrough)."""
        return None if value is None else json.dumps(
            value, default=str, ensure_ascii=False)

    @classmethod
    def record(cls, *, entity_type: str, entity_id, action: str,
               before: Optional[Any] = None, after: Optional[Any] = None,
               actor_user_id: Optional[int] = None) -> "AuditLog":
        """Create and persist one audit row; returns it."""
        row = cls(entity_type=entity_type,
                  entity_id=str(entity_id), action=action,
                  before_json=cls.dumps(before),
                  after_json=cls.dumps(after),
                  actor_user_id=actor_user_id, occurred_at=_now())
        row.save()
        return row


class AsyncAuditLog(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`AuditLog`."""
    @classmethod
    def table_name(cls):
        return "audit_log"

    id: Optional[int] = None
    entity_type: str
    entity_id: str
    action: str
    before_json: Optional[str] = None
    after_json: Optional[str] = None
    actor_user_id: Optional[int] = None
    occurred_at: datetime

    c: ClassVar[FieldProxy] = FieldProxy()

    @staticmethod
    def dumps(value: Optional[Any]) -> Optional[str]:
        return None if value is None else json.dumps(
            value, default=str, ensure_ascii=False)

    @classmethod
    async def record(cls, *, entity_type: str, entity_id, action: str,
                     before: Optional[Any] = None,
                     after: Optional[Any] = None,
                     actor_user_id: Optional[int] = None) -> "AsyncAuditLog":
        row = cls(entity_type=entity_type,
                  entity_id=str(entity_id), action=action,
                  before_json=cls.dumps(before),
                  after_json=cls.dumps(after),
                  actor_user_id=actor_user_id, occurred_at=_now())
        await row.save()
        return row


@register_table("audit_log", "audit")
def create_audit_log_table(dialect, table_name: str = "audit_log"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "id", IntegerType(dialect),
                         constraints=pk(dialect)),
        ColumnDefinition(dialect, "entity_type", TextType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "entity_id", TextType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "action", TextType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "before_json", TextType(dialect)),
        ColumnDefinition(dialect, "after_json", TextType(dialect)),
        ColumnDefinition(dialect, "actor_user_id", IntegerType(dialect)),
        ColumnDefinition(dialect, "occurred_at", TimestampType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ])
