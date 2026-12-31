# tests/user_app/test_bootstrap_admin.py
"""The optional first-administrator grant is idempotent and opt-in."""

from __future__ import annotations

from rhosocial.user_app.profile import create_user_async
from rhosocial.user.models.rbac.models import AsyncRole, AsyncUserRole
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import _grant_bootstrap_admin


def _settings(*, sub: str = "", email: str = "") -> Settings:
    return Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        bootstrap_admin_sub=sub,
        bootstrap_admin_email=email,
        session_secret="bootstrap-secret",
        session_cookie="ut_session",
        session_secure=False,
    )


async def test_the_configured_subject_gets_identity_admin_once(db):
    user = await create_user_async("bootstrap", "bootstrap@example.io")
    role = AsyncRole(name="identity_admin", description="test administrator")
    await role.save()
    settings = _settings(sub="bootstrap-sub")

    claims = {"sub": "bootstrap-sub", "email": "bootstrap@example.io"}
    await _grant_bootstrap_admin(settings, user, claims)
    await _grant_bootstrap_admin(settings, user, claims)

    links = await AsyncUserRole.query().where(AsyncUserRole.c.user_id == user.id).all()
    assert [link.role_id for link in links] == [role.id]


async def test_an_unconfigured_or_other_subject_gets_nothing(db):
    user = await create_user_async("other", "other@example.io")
    role = AsyncRole(name="identity_admin", description="test administrator")
    await role.save()

    await _grant_bootstrap_admin(_settings(), user, {"sub": "other"})
    await _grant_bootstrap_admin(_settings(email="admin@example.io"), user, {"sub": "other"})

    assert await AsyncUserRole.query().where(AsyncUserRole.c.user_id == user.id).all() == []

async def test_the_bootstrap_email_requires_a_verified_claim(db):
    user = await create_user_async("bootstrap-email", "bootstrap-email@example.io")
    role = AsyncRole(name="identity_admin", description="test administrator")
    await role.save()
    settings = _settings(email="bootstrap-email@example.io")

    unverified = {
        "sub": "other-sub",
        "email": "bootstrap-email@example.io",
        "email_verified": False,
    }
    await _grant_bootstrap_admin(settings, user, unverified)
    assert await AsyncUserRole.query().where(AsyncUserRole.c.user_id == user.id).all() == []

    verified = {**unverified, "email_verified": True}
    await _grant_bootstrap_admin(settings, user, verified)
    links = await AsyncUserRole.query().where(AsyncUserRole.c.user_id == user.id).all()
    assert [link.role_id for link in links] == [role.id]
