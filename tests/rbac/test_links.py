# tests/rhosocial/activerecord_test/rbac/test_links.py
"""Opt-in relation-link factories (base entities stay relation-free)."""
import pytest

from rhosocial.user.models.identity.models import User, AsyncUser
from rhosocial.user.models.rbac.groups import UserGroup
from rhosocial.user.models.links import (
    user_with_roles, user_with_groups,
)
from rhosocial.user_app.links import user_with_profile

from helpers import make_user, make_user_async, make_role, assign


class TestSyncLinks:

    def test_user_profile_link(self, sync_db):
        u = make_user("alice")
        LinkedUser = user_with_profile(User)
        found = LinkedUser.find_one(u.id)
        assert found.info().username == "alice"

    def test_user_roles_link(self, sync_db):
        u = make_user("alice")
        r = make_role("admin")
        assign(u, r)

        LinkedUser = user_with_roles(User)
        found = LinkedUser.find_one(u.id)
        assert len(found.user_roles()) == 1
        assert found.user_roles()[0].role().name == "admin"

    def test_user_groups_link(self, sync_db):
        from rhosocial.user.models.rbac.groups import Group
        u = make_user("alice")
        g = Group(name="staff")
        g.save()
        UserGroup(user_id=u.id, group_id=g.id).save()

        LinkedUser = user_with_groups(User)
        found = LinkedUser.find_one(u.id)
        assert [x.group().name for x in found.user_groups()] == ["staff"]

    def test_base_entity_stays_relation_free(self):
        assert "info" not in User.__dict__
        assert "user_roles" not in User.__dict__

    def test_factory_is_cached(self):
        assert user_with_profile(User) is user_with_profile(User)


class TestAsyncLinks:

    @pytest.mark.asyncio
    async def test_user_profile_link(self, async_db):
        u = await make_user_async("alice")
        LinkedUser = user_with_profile(AsyncUser)
        found = await LinkedUser.find_one(u.id)
        assert (await found.info()).username == "alice"
