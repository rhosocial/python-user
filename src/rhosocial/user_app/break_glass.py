# src/rhosocial/user_app/break_glass.py
"""A narrow, token-gated recovery path for a locked-out deployment.

Normal role management refuses to remove the last super administrator. If that
guard is ever bypassed at the database level, or the only administrator loses
their Keycloak account, an operator can use this command with the deployment's
break-glass token. The grant is audited; rotate the token after use.
"""

from __future__ import annotations

import hmac
import os
from typing import Optional

from rhosocial.user.identity.models import User
from rhosocial.user.rbac.models import Role, UserRole
from rhosocial.user.audit import AuditLog


class BreakGlassError(RuntimeError):
    """The break-glass token is absent or invalid, or the target is unusable."""


def grant_super_admin(
    user_id: int,
    *,
    token: Optional[str],
    reason: str,
    actor_user_id: Optional[int] = None,
) -> dict:
    """Grant ``super_admin`` despite the last-admin guard, with an audit row."""
    expected = os.environ.get("USER_BREAK_GLASS_TOKEN", "")
    presented = token or ""
    if not expected:
        raise BreakGlassError("USER_BREAK_GLASS_TOKEN is not configured")
    if not hmac.compare_digest(presented, expected):
        raise BreakGlassError("invalid break-glass token")
    if not reason.strip():
        raise BreakGlassError("a break-glass reason is required")
    user = User.find_one(user_id)
    if user is None:
        raise BreakGlassError(f"user {user_id} not found")
    role = Role.query().where(Role.c.name == "super_admin").all()
    if not role:
        raise BreakGlassError("super_admin role is missing")
    existing = (
        UserRole.query()
        .where(UserRole.c.user_id == user_id)
        .where(UserRole.c.role_id == role[0].id)
        .all()
    )
    if not existing:
        UserRole(user_id=user_id, role_id=role[0].id).save()
    AuditLog.record(
        entity_type="user",
        entity_id=user_id,
        action="break_glass_grant",
        after={"role": "super_admin", "reason": reason},
        actor_user_id=actor_user_id,
    )
    return {"user_id": user_id, "role": "super_admin", "created": not existing}


__all__ = ["BreakGlassError", "grant_super_admin"]
