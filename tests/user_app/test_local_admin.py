# tests/user_app/test_local_admin.py
"""The first-administrator bootstrap: explicit password, one administrator."""

from __future__ import annotations

import pytest

from rhosocial.user.app.local.admin import create_identity_admin_async
from rhosocial.user.app.local.profile import user_info_async
from rhosocial.user.identity.models import AsyncUser
from rhosocial.user.rbac.models import AsyncRole, AsyncUserRole

ADMIN_PASSWORD = "correct horse battery"


async def test_the_first_admin_gets_the_identity_admin_role(db):
    user = await create_identity_admin_async(
        "root", "root@example.com", ADMIN_PASSWORD, display_name="Root"
    )

    info = await user_info_async(user)
    assert info.username == "root"
    assert info.email == "root@example.com"

    links = await AsyncUserRole.query().where(AsyncUserRole.c.user_id == user.id).all()
    assert len(links) == 1
    role = await AsyncRole.find_one(links[0].role_id)
    assert role.name == "identity_admin"


async def test_a_second_bootstrap_admin_is_refused(db):
    await create_identity_admin_async("root", "root@example.com", ADMIN_PASSWORD)

    with pytest.raises(ValueError, match="already exists"):
        await create_identity_admin_async("root2", "root2@example.com", ADMIN_PASSWORD)
    assert await AsyncUser.query().count() == 1


async def test_the_bootstrap_password_policy_is_enforced(db):
    with pytest.raises(ValueError):
        await create_identity_admin_async("root", "root@example.com", "short")
    assert await AsyncUser.query().count() == 0
