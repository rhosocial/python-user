# src/rhosocial/user/app/local/sync_outbox.py
"""Durable outbox for tracker directory status changes.

The tracker sync is best-effort: the identity status and the local status have
already changed when the HTTP call runs. A failed call is recorded here and retried on
the next flush (app startup, the periodic task, or ``rar-user sync flush``), so
a tracker outage does not silently leave a stale ``disabled_at``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated, ClassVar, Optional

from rhosocial.activerecord.backend.expression.types import (
    BooleanType,
    IntegerType,
    TextType,
    TimestampType,
    VarCharType,
)
from rhosocial.activerecord.base import UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import DefaultTimestampMixin, IntegerPKMixin
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from rhosocial.user._sources import register_source


def _now() -> datetime:
    return datetime.now(timezone.utc)


@register_source("local_app")
class SyncEvent(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One tracker status change waiting for successful delivery."""

    @classmethod
    def table_name(cls):
        return "app_sync_events"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    issuer: Annotated[str, UseSqlType(VarCharType(length=255))]
    subject: Annotated[str, UseSqlType(VarCharType(length=255))]
    disabled: Annotated[bool, UseSqlType(BooleanType())]
    reason: Annotated[Optional[str], UseSqlType(TextType())] = None
    attempts: Annotated[int, UseSqlType(IntegerType())] = 0
    next_attempt_at: Annotated[datetime, UseSqlType(TimestampType())]
    sent_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    last_error: Annotated[Optional[str], UseSqlType(TextType())] = None

    #: A pending status change is meaningless once the account is gone.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncSyncEvent(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`SyncEvent`."""

    @classmethod
    def table_name(cls):
        return "app_sync_events"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    issuer: Annotated[str, UseSqlType(VarCharType(length=255))]
    subject: Annotated[str, UseSqlType(VarCharType(length=255))]
    disabled: Annotated[bool, UseSqlType(BooleanType())]
    reason: Annotated[Optional[str], UseSqlType(TextType())] = None
    attempts: Annotated[int, UseSqlType(IntegerType())] = 0
    next_attempt_at: Annotated[datetime, UseSqlType(TimestampType())]
    sent_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    last_error: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


def _backoff(attempts: int) -> datetime:
    seconds = min(3600, 30 * (2 ** min(attempts, 7)))
    return _now() + timedelta(seconds=seconds)


def enqueue(
    *,
    user_id: int,
    issuer: str,
    subject: str,
    disabled: bool,
    reason: Optional[str],
    error: str = "",
    model=SyncEvent,
) -> object:
    row = model(
        user_id=user_id,
        issuer=issuer,
        subject=subject,
        disabled=disabled,
        reason=reason,
        attempts=0,
        next_attempt_at=_now(),
        last_error=error or None,
    )
    row.save()
    return row


async def enqueue_async(
    *,
    user_id: int,
    issuer: str,
    subject: str,
    disabled: bool,
    reason: Optional[str],
    error: str = "",
    model=AsyncSyncEvent,
) -> object:
    row = model(
        user_id=user_id,
        issuer=issuer,
        subject=subject,
        disabled=disabled,
        reason=reason,
        attempts=0,
        next_attempt_at=_now(),
        last_error=error or None,
    )
    await row.save()
    return row


__all__ = ["AsyncSyncEvent", "SyncEvent", "enqueue", "enqueue_async"]
