# tests/rhosocial/activerecord_test/rbac/test_rbac_relations_async.py
"""Async relation tests (mirror of test_rbac_relations.py)."""

import pytest

from rhosocial.user.models.rbac.models import AsyncUserRole, AsyncRolePermission
from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncUserGroup

from helpers import make_user_async, make_role_async


class TestAsyncRelations:

    @pytest.mark.asyncio
    async def test_user_role_many_to_many(self, async_db):
        u = await make_user_async("alice")
        r = await make_role_async("admin")
        await AsyncUserRole(user_id=u.id, role_id=r.id).save()

        links = await AsyncUserRole.query().where(
            AsyncUserRole.c.user_id == u.id).all()
        assert len(links) == 1
        assert (await links[0].role()).name == "admin"

    @pytest.mark.asyncio
    async def test_role_permission_many_to_many(self, async_db):
        from rhosocial.user.models.rbac.models import AsyncPermission
        r = await make_role_async("admin")
        p = AsyncPermission(name="read_doc", resource="doc", action="read")
        await p.save()
        await AsyncRolePermission(role_id=r.id, permission_id=p.id).save()

        links = await AsyncRolePermission.query().where(
            AsyncRolePermission.c.role_id == r.id).all()
        assert (await links[0].permission()).resource == "doc"

    @pytest.mark.asyncio
    async def test_group_self_reference(self, async_db):
        parent = AsyncGroup(name="parent")
        await parent.save()
        child = AsyncGroup(name="child", parent_id=parent.id)
        await child.save()

        assert (await child.parent()).name == "parent"

    @pytest.mark.asyncio
    async def test_user_group_many_to_many(self, async_db):
        u = await make_user_async("alice")
        g = AsyncGroup(name="staff")
        await g.save()
        await AsyncUserGroup(user_id=u.id, group_id=g.id).save()

        links = await AsyncUserGroup.query().where(
            AsyncUserGroup.c.user_id == u.id).all()
        assert (await links[0].group()).name == "staff"
