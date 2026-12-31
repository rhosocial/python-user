# tests/rhosocial/activerecord_test/rbac/test_rbac_checker_async.py
"""Async RBAC decision-engine tests (mirror of test_rbac_checker.py)."""

import pytest

from rhosocial.user.models.rbac.models import AsyncUserRole
from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncGroupRole, AsyncUserGroup
from rhosocial.user.rbac.checker import AsyncPermissionChecker

from helpers import make_user_async, make_role_async, grant_async


async def _assign(user, *roles):
    for r in roles:
        await AsyncUserRole(user_id=user.id, role_id=r.id).save()


class TestAsyncChecker:

    @pytest.mark.asyncio
    async def test_allows_via_direct_role(self, async_db):
        u = await make_user_async("alice")
        r = await make_role_async("admin")
        await grant_async(r, "user", "delete")
        await _assign(u, r)

        checker = AsyncPermissionChecker()
        assert await checker.can(u, "delete", "user") is True
        assert await checker.can(u, "update", "user") is False

    @pytest.mark.asyncio
    async def test_deny_overrides_allow(self, async_db):
        u = await make_user_async("alice")
        r_allow = await make_role_async("editor")
        r_deny = await make_role_async("restricted")
        await grant_async(r_allow, "user", "delete", effect="allow",
                          name="allow_del")
        await grant_async(r_deny, "user", "delete", effect="deny",
                          name="deny_del")
        await _assign(u, r_allow, r_deny)

        assert await AsyncPermissionChecker().can(
            u, "delete", "user") is False

    @pytest.mark.asyncio
    async def test_instance_specific_overrides_wildcard(self, async_db):
        u = await make_user_async("alice")
        r = await make_role_async("editor")
        await grant_async(r, "doc", "edit", name="wild_edit")
        await grant_async(r, "doc", "edit", effect="deny", instance="42",
              name="deny_42")
        await _assign(u, r)

        checker = AsyncPermissionChecker()
        assert await checker.can(u, "edit", "doc", "42") is False
        assert await checker.can(u, "edit", "doc", "99") is True

    @pytest.mark.asyncio
    async def test_group_inheritance_propagates_role(self, async_db):
        u = await make_user_async("alice")
        parent = AsyncGroup(name="Admins")
        await parent.save()
        child = AsyncGroup(name="SuperAdmins", parent_id=parent.id)
        await child.save()
        r = await make_role_async("admin")
        await grant_async(r, "user", "delete")
        await AsyncGroupRole(group_id=parent.id, role_id=r.id).save()
        await AsyncUserGroup(user_id=u.id, group_id=child.id).save()

        assert await AsyncPermissionChecker().can(
            u, "delete", "user") is True

    @pytest.mark.asyncio
    async def test_cache_hit_and_invalidation(self, async_db):
        u = await make_user_async("alice")
        r = await make_role_async("admin")
        await grant_async(r, "user", "delete")
        checker = AsyncPermissionChecker()

        assert await checker.can(u, "delete", "user") is False
        await _assign(u, r)
        assert await checker.can(u, "delete", "user") is False
        checker.invalidate(u.id)
        assert await checker.can(u, "delete", "user") is True

    @pytest.mark.asyncio
    async def test_bulk_assign_and_revoke(self, async_db):
        u1 = await make_user_async("alice")
        u2 = await make_user_async("bob")
        r1 = await make_role_async("admin")
        r2 = await make_role_async("editor")

        checker = AsyncPermissionChecker()
        assert await checker.assign_roles_to_users(
            [u1.id, u2.id], [r1.id, r2.id]) == 4
        assert await checker.assign_roles_to_users(
            [u1.id, u2.id], [r1.id, r2.id]) == 0
        assert await checker.revoke_role(u1.id, r1.id) == 1
        assert await checker.revoke_role(u1.id, r1.id) == 0
