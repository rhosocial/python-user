# tests/rbac/test_break_glass.py
"""Break-glass is token-gated, explicit and audited."""

import pytest

from rhosocial.user.audit import AuditLog
from rhosocial.user.identity.models import User
from rhosocial.user.rbac.models import Role, UserRole
from rhosocial.user_app.break_glass import BreakGlassError, grant_super_admin


def _seed():
    user = User()
    user.save()
    role = Role(name="super_admin")
    role.save()
    return user, role


def test_the_configured_token_grants_super_admin(sync_db, monkeypatch):
    monkeypatch.setenv("USER_BREAK_GLASS_TOKEN", "recovery-secret")
    user, role = _seed()

    result = grant_super_admin(user.id, token="recovery-secret", reason="locked out")

    assert result == {"user_id": user.id, "role": "super_admin", "created": True}
    assert UserRole.query().where(UserRole.c.user_id == user.id).all()[0].role_id == role.id
    audit = AuditLog.query().all()
    assert audit[-1].action == "break_glass_grant"
    assert "locked out" in (audit[-1].after_json or "")


def test_a_wrong_or_missing_token_is_refused(sync_db, monkeypatch):
    monkeypatch.setenv("USER_BREAK_GLASS_TOKEN", "recovery-secret")
    user, _ = _seed()

    with pytest.raises(BreakGlassError, match="invalid"):
        grant_super_admin(user.id, token="wrong", reason="nope")
    with pytest.raises(BreakGlassError, match="reason"):
        grant_super_admin(user.id, token="recovery-secret", reason="  ")
