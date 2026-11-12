# src/rhosocial/user/audit/models.py
"""Append-only audit log.

One row per recorded change. Rows are never updated or deleted by the
framework. ``before``/``after`` are TEXT-serialised JSON so every backend
(including Firebird, which lacks a native JSON type) stores them uniformly.
"""

import json
from datetime import datetime, timezone
from typing import Any, ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import (
    IdentityAttribute,
    UseColumnAttributes,
    UseSqlType,
)
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, TimestampType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from .._sources import register_source


def _now() -> datetime:
    return datetime.now(timezone.utc)


@register_source("audit")
class AuditLog(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Immutable audit row for one entity change."""
    @classmethod
    def table_name(cls):
        return "audit_log"

    id: Annotated[
        Optional[int],
        UseSqlType(IntegerType()),
        UseColumnAttributes(IdentityAttribute()),
    ] = None
    entity_type: Annotated[str, UseSqlType(TextType())]  # 'user' | 'credential'
    entity_id: Annotated[str, UseSqlType(TextType())]  # stringified PK
    action: Annotated[str, UseSqlType(TextType())]  # 'created' | 'updated' | ...
    before_json: Annotated[Optional[str], UseSqlType(TextType())] = None
    after_json: Annotated[Optional[str], UseSqlType(TextType())] = None
    actor_user_id: Annotated[Optional[int], UseSqlType(IntegerType())] = None
    occurred_at: Annotated[datetime, UseSqlType(TimestampType())]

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

    id: Annotated[
        Optional[int],
        UseSqlType(IntegerType()),
        UseColumnAttributes(IdentityAttribute()),
    ] = None
    entity_type: Annotated[str, UseSqlType(TextType())]
    entity_id: Annotated[str, UseSqlType(TextType())]
    action: Annotated[str, UseSqlType(TextType())]
    before_json: Annotated[Optional[str], UseSqlType(TextType())] = None
    after_json: Annotated[Optional[str], UseSqlType(TextType())] = None
    actor_user_id: Annotated[Optional[int], UseSqlType(IntegerType())] = None
    occurred_at: Annotated[datetime, UseSqlType(TimestampType())]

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
