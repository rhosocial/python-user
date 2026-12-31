# tests/user_app/test_super_admin_guard.py
"""The last active super administrator cannot lock the deployment out."""

from __future__ import annotations

import pytest

from rhosocial.user_app.management import (
    revoke_role_async,
    set_user_status_async,
    update_user_profile_async,
)
from rhosocial.user_app.profile import create_user_async
from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncGroupRole, AsyncUserGroup
from rhosocial.user.models.rbac.models import AsyncRole, AsyncUserRole


async def _with_role(username: str, role_name: str):
    user = await create_user_async(username, f"{username}@example.io")
    role = await AsyncRole.find_one(AsyncRole.c.name == role_name)
    if role is None:
        role = AsyncRole(name=role_name)
        await role.save()
    await AsyncUserRole(user_id=user.id, role_id=role.id).save()
    return user, role


async def _super_admin(username: str):
    return await _with_role(username, "super_admin")


async def test_the_only_super_admin_cannot_be_disabled(db):
    user, _ = await _super_admin("only-super")

    with pytest.raises(ValueError, match="last active super_admin"):
        await set_user_status_async(user.id, "disabled")

    with pytest.raises(ValueError, match="last active super_admin"):
        await update_user_profile_async(user.id, status="disabled")


async def test_the_only_super_admin_cannot_lose_the_role(db):
    user, role = await _super_admin("only-super")

    with pytest.raises(ValueError, match="last active super_admin"):
        await revoke_role_async(user.id, role.id)


async def test_one_of_two_super_admins_can_be_removed_until_one_remains(db):
    first, _ = await _super_admin("first-super")
    second, _ = await _super_admin("second-super")

    await set_user_status_async(first.id, "disabled")
    with pytest.raises(ValueError, match="last active super_admin"):
        await set_user_status_async(second.id, "disabled")


async def test_revoking_one_of_two_super_admins_leaves_the_last_protected(db):
    first, first_role = await _super_admin("first-super")
    second, second_role = await _super_admin("second-super")

    await revoke_role_async(first.id, first_role.id)
    with pytest.raises(ValueError, match="last active super_admin"):
        await revoke_role_async(second.id, second_role.id)


async def test_a_group_inherited_super_admin_counts_as_active(db):
    user = await create_user_async("group-super", "group-super@example.io")
    role = AsyncRole(name="super_admin")
    await role.save()
    group = AsyncGroup(name="root-group")
    await group.save()
    await AsyncGroupRole(group_id=group.id, role_id=role.id).save()
    await AsyncUserGroup(user_id=user.id, group_id=group.id).save()

    with pytest.raises(ValueError, match="last active super_admin"):
        await set_user_status_async(user.id, "disabled")


async def test_an_ordinary_user_can_be_disabled(db):
    user = await create_user_async("ordinary", "ordinary@example.io")

    updated = await set_user_status_async(user.id, "disabled")

    assert updated["status"] == "disabled"
