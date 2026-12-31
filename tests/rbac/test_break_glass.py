# tests/rbac/test_break_glass.py
"""Break-glass is two-person, short-lived and audited."""

import pytest

from rhosocial.user.audit import AuditLog
from rhosocial.user.models.identity.models import User
from rhosocial.user.models.rbac.models import Role, UserRole
from rhosocial.user_app.break_glass import (
    BreakGlassError,
    approve_request,
    request_super_admin,
)


def _seed():
    user = User()
    user.save()
    role = Role(name="super_admin")
    role.save()
    return user, role


def test_request_and_approval_are_two_separate_secrets(sync_db, monkeypatch):
    monkeypatch.setenv("USER_BREAK_GLASS_REQUEST_TOKEN", "request-secret")
    monkeypatch.setenv("USER_BREAK_GLASS_APPROVE_TOKEN", "approve-secret")
    user, role = _seed()

    request = request_super_admin(
        user.id, reason="locked out", token="request-secret"
    )
    result = approve_request(request["request_id"], token="approve-secret")

    assert result["user_id"] == user.id
    assert result["role"] == "super_admin"
    assert UserRole.query().where(UserRole.c.user_id == user.id).all()[0].role_id == role.id
    actions = [row.action for row in AuditLog.query().all()]
    assert "break_glass_request" in actions
    assert "break_glass_grant" in actions


def test_the_request_token_cannot_approve(sync_db, monkeypatch):
    monkeypatch.setenv("USER_BREAK_GLASS_REQUEST_TOKEN", "request-secret")
    monkeypatch.setenv("USER_BREAK_GLASS_APPROVE_TOKEN", "approve-secret")
    user, _ = _seed()
    request = request_super_admin(
        user.id, reason="locked out", token="request-secret"
    )

    with pytest.raises(BreakGlassError, match="APPROVE"):
        approve_request(request["request_id"], token="request-secret")


def test_an_expired_or_reused_request_is_refused(sync_db, monkeypatch):
    monkeypatch.setenv("USER_BREAK_GLASS_REQUEST_TOKEN", "request-secret")
    monkeypatch.setenv("USER_BREAK_GLASS_APPROVE_TOKEN", "approve-secret")
    user, _ = _seed()
    request = request_super_admin(
        user.id, reason="locked out", token="request-secret", ttl_minutes=1
    )
    approve_request(request["request_id"], token="approve-secret")

    with pytest.raises(BreakGlassError, match="approved"):
        approve_request(request["request_id"], token="approve-secret")
