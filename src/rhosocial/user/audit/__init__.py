# src/rhosocial/user/audit/__init__.py
"""Audit domain — append-only change log over the shared event bus.

Adopt-by-import: importing this package subscribes a persistence writer to
``rhosocial.user.events``; every subsequent event with the standard payload
keys (entity_type / entity_id / actor_user_id / before / after) is
persisted. Until a backend is bound to AuditLog the writer is a no-op, so
capability modules can emit unconditionally.
"""

from ..models.audit import models as _models  # noqa: F401  (registers audit_log)
from ..models.audit.models import AuditLog, AsyncAuditLog

from .. import events


def _write_sync(event: str, **payload):
    if AuditLog.__backend__ is None:
        return  # not bound yet — no-op (adopt-by-bind semantics)
    if not isinstance(payload.get("entity_type"), str):
        return  # ignore events that are not entity changes
    AuditLog.record(
        entity_type=payload["entity_type"],
        entity_id=payload.get("entity_id", ""),
        action=event,
        before=payload.get("before"),
        after=payload.get("after"),
        actor_user_id=payload.get("actor_user_id"),
    )


async def _write_async(event: str, **payload):
    if AsyncAuditLog.__backend__ is None:
        return
    if not isinstance(payload.get("entity_type"), str):
        return
    await AsyncAuditLog.record(
        entity_type=payload["entity_type"],
        entity_id=payload.get("entity_id", ""),
        action=event,
        before=payload.get("before"),
        after=payload.get("after"),
        actor_user_id=payload.get("actor_user_id"),
    )


events.subscribe("*", _write_sync)
events.subscribe_async("*", _write_async)

__all__ = ["AuditLog", "AsyncAuditLog"]
