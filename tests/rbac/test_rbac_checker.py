# tests/rhosocial/activerecord_test/rbac/test_rbac_checker.py
"""Sync RBAC decision-engine tests: allow/deny, instance tier, groups, cache.

Mirrored by test_rbac_checker_async.py.
"""

from rhosocial.user.models.rbac.models import UserRole
from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup
from rhosocial.user.rbac.checker import PermissionChecker

from helpers import make_user, make_role, grant, assign


class TestSyncChecker:

    def test_allows_via_direct_role(self, sync_db):
        u = make_user("alice")
        r = make_role("admin")
        grant(r, "user", "delete")
        assign(u, r)

        checker = PermissionChecker()
        assert checker.can(u, "delete", "user") is True
        assert checker.can(u, "update", "user") is False

    def test_denies_without_permission(self, sync_db):
        u = make_user("alice")
        assert PermissionChecker().can(u, "delete", "user") is False

    def test_deny_overrides_allow(self, sync_db):
        u = make_user("alice")
        r_allow = make_role("editor")
        r_deny = make_role("restricted")
        grant(r_allow, "user", "delete", effect="allow", name="allow_del")
        grant(r_deny, "user", "delete", effect="deny", name="deny_del")
        assign(u, r_allow, r_deny)

        assert PermissionChecker().can(u, "delete", "user") is False

    def test_instance_specific_overrides_wildcard(self, sync_db):
        u = make_user("alice")
        r = make_role("editor")
        grant(r, "doc", "edit", instance=None, name="wild_edit")
        grant(r, "doc", "edit", effect="deny", instance="42",
              name="deny_42")
        assign(u, r)

        checker = PermissionChecker()
        assert checker.can(u, "edit", "doc", "42") is False
        assert checker.can(u, "edit", "doc", "99") is True
        assert checker.can(u, "edit", "doc") is True

    def test_group_inheritance_propagates_role(self, sync_db):
        u = make_user("alice")
        parent = Group(name="Admins")
        parent.save()
        child = Group(name="SuperAdmins", parent_id=parent.id)
        child.save()
        r = make_role("admin")
        grant(r, "user", "delete")
        GroupRole(group_id=parent.id, role_id=r.id).save()
        UserGroup(user_id=u.id, group_id=child.id).save()

        # role attached to the PARENT group; user is in the CHILD group.
        assert PermissionChecker().can(u, "delete", "user") is True

    def test_cache_hit_and_invalidation(self, sync_db):
        u = make_user("alice")
        r = make_role("admin")
        grant(r, "user", "delete")
        checker = PermissionChecker()

        assert checker.can(u, "delete", "user") is False  # no assignment yet
        assign(u, r)
        assert checker.can(u, "delete", "user") is False  # cached negative
        checker.invalidate(u.id)
        assert checker.can(u, "delete", "user") is True

    def test_bulk_assign_and_revoke(self, sync_db):
        u1 = make_user("alice")
        u2 = make_user("bob")
        r1 = make_role("admin")
        r2 = make_role("editor")

        checker = PermissionChecker()
        assert checker.assign_roles_to_users([u1.id, u2.id],
                                             [r1.id, r2.id]) == 4
        assert checker.assign_roles_to_users([u1.id, u2.id],
                                             [r1.id, r2.id]) == 0

        assert len(UserRole.query().where(
            UserRole.c.user_id == u1.id).all()) == 2
        assert checker.revoke_role(u1.id, r1.id) == 1
        assert len(UserRole.query().where(
            UserRole.c.user_id == u1.id).all()) == 1
        assert checker.revoke_role(u1.id, r1.id) == 0
