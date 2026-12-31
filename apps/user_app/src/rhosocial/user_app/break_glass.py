# apps/user_app/src/rhosocial/user_app/break_glass.py
"""Two-person, short-lived recovery for a locked-out deployment.

Normal role management refuses to remove the last super administrator. If that
guard is bypassed at the database level, or the only administrator loses their
Keycloak account, recovery requires two separate secrets:

1. one operator creates a short-lived request with the request token;
2. a second operator approves it with the approval token.

The approval is one-time and audited. Tokens live in the environment and should
be rotated after use; they are never stored in the database.
"""

from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated, ClassVar, Optional

from rhosocial.activerecord.base import UseConstraint, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnDefaultConstraint
from rhosocial.activerecord.backend.expression.types import (
    IntegerType,
    TextType,
    TimestampType,
    VarCharType,
)
from rhosocial.activerecord.field import DefaultTimestampMixin, IntegerPKMixin
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from rhosocial.user._sources import register_source
from rhosocial.user.audit import AuditLog
from rhosocial.user.models.identity.models import User
from rhosocial.user.models.rbac.models import Role, UserRole

from .settings import EnvironmentNames

REQUEST_PENDING = "pending"
REQUEST_APPROVED = "approved"
REQUEST_EXPIRED = "expired"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


@register_source("user_app")
class BreakGlassRequest(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One short-lived request awaiting a second operator's approval."""

    @classmethod
    def table_name(cls):
        return "app_break_glass_requests"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    reason: Annotated[str, UseSqlType(TextType())]
    expires_at: Annotated[datetime, UseSqlType(TimestampType())]
    status: Annotated[
        str,
        UseSqlType(VarCharType(length=16)),
        UseConstraint(ColumnDefaultConstraint, value=REQUEST_PENDING),
    ] = REQUEST_PENDING
    approved_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    #: The recovery record keeps its subject from disappearing.
    __foreign_keys__ = {
        "user_id": ("users", "id", "restrict"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncBreakGlassRequest(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`BreakGlassRequest`."""

    @classmethod
    def table_name(cls):
        return "app_break_glass_requests"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    reason: Annotated[str, UseSqlType(TextType())]
    expires_at: Annotated[datetime, UseSqlType(TimestampType())]
    status: Annotated[
        str,
        UseSqlType(VarCharType(length=16)),
        UseConstraint(ColumnDefaultConstraint, value=REQUEST_PENDING),
    ] = REQUEST_PENDING
    approved_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class BreakGlassError(RuntimeError):
    """A token, request or target makes break-glass unusable."""


def _check(token: Optional[str], field: str) -> None:
    names = EnvironmentNames.from_environment()
    expected = names.read(field)
    if not expected:
        raise BreakGlassError(f"{names.key(field)} is not configured")
    if not hmac.compare_digest(token or "", expected):
        raise BreakGlassError(f"invalid {names.key(field)} token")


def request_super_admin(
    user_id: int,
    *,
    reason: str,
    token: Optional[str],
    ttl_minutes: int = 15,
) -> dict:
    """Create a pending request; approval needs a different token."""
    _check(token, "BREAK_GLASS_REQUEST_TOKEN")
    if not reason.strip():
        raise BreakGlassError("a break-glass reason is required")
    if User.find_one(user_id) is None:
        raise BreakGlassError(f"user {user_id} not found")
    if not Role.query().where(Role.c.name == "super_admin").all():
        raise BreakGlassError("super_admin role is missing")
    request = BreakGlassRequest(
        user_id=user_id,
        reason=reason,
        expires_at=_now() + timedelta(minutes=max(1, ttl_minutes)),
    )
    request.save()
    AuditLog.record(
        entity_type="user",
        entity_id=user_id,
        action="break_glass_request",
        after={"request_id": request.id, "reason": reason},
    )
    return {
        "request_id": request.id,
        "expires_at": request.expires_at.isoformat(),
        "status": request.status,
    }


def approve_request(request_id: int, *, token: Optional[str]) -> dict:
    """Approve one pending request with the second operator's token."""
    _check(token, "BREAK_GLASS_APPROVE_TOKEN")
    request = BreakGlassRequest.find_one(request_id)
    if request is None:
        raise BreakGlassError(f"request {request_id} not found")
    if request.status != REQUEST_PENDING:
        raise BreakGlassError(f"request {request_id} is {request.status}")
    if _aware(request.expires_at) <= _now():
        request.status = REQUEST_EXPIRED
        request.save()
        raise BreakGlassError(f"request {request_id} has expired")
    role = Role.query().where(Role.c.name == "super_admin").all()
    if not role:
        raise BreakGlassError("super_admin role is missing")
    existing = (
        UserRole.query()
        .where(UserRole.c.user_id == request.user_id)
        .where(UserRole.c.role_id == role[0].id)
        .all()
    )
    if not existing:
        UserRole(user_id=request.user_id, role_id=role[0].id).save()
    request.status = REQUEST_APPROVED
    request.approved_at = _now()
    request.save()
    from .epoch import bump_epoch

    bump_epoch()
    AuditLog.record(
        entity_type="user",
        entity_id=request.user_id,
        action="break_glass_grant",
        after={"request_id": request_id, "role": "super_admin", "reason": request.reason},
    )
    return {
        "request_id": request_id,
        "user_id": request.user_id,
        "role": "super_admin",
        "created": not existing,
    }


__all__ = [
    "BreakGlassError",
    "BreakGlassRequest",
    "AsyncBreakGlassRequest",
    "REQUEST_APPROVED",
    "REQUEST_EXPIRED",
    "REQUEST_PENDING",
    "request_super_admin",
    "approve_request",
]
