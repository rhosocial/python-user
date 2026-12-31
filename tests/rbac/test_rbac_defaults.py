# tests/rbac/test_rbac_defaults.py
"""The seedable default RBAC policy: definitions, idempotency and decisions.

The preset is definitions only -- no users, no groups -- so these tests seed
into a fresh schema and then assign the roles the way a deployment would.
"""

from rhosocial.user.models.identity.models import User
from rhosocial.user.rbac.checker import PermissionChecker
from rhosocial.user.rbac.defaults import (
    DEFAULT_PERMISSIONS,
    DEFAULT_ROLES,
    DEFAULT_ROLE_PERMISSIONS,
    seed_default_rbac,
)
from rhosocial.user.models.rbac.models import Permission, Role, RolePermission

from helpers import assign, make_user


def _role(name: str) -> Role:
    rows = Role.query().where(Role.c.name == name).all()
    assert rows, f"preset role {name!r} was not seeded"
    return rows[0]


def _user_with(role_name: str, username: str):
    user = make_user(username)
    assign(user, _role(role_name))
    return user


class TestSeed:
    def test_seeds_definitions_and_no_people(self, sync_db):
        counts = seed_default_rbac(sync_db)

        assert counts["roles"] == len(DEFAULT_ROLES)
        assert counts["permissions"] == len(DEFAULT_PERMISSIONS)
        assert counts["users"] == 0
        assert sorted(role.name for role in Role.query().all()) == sorted(
            role["name"] for role in DEFAULT_ROLES
        )
        assert User.query().all() == []

    def test_seed_is_idempotent(self, sync_db):
        seed_default_rbac(sync_db)
        counts = seed_default_rbac(sync_db)

        assert all(count == 0 for count in counts.values()), counts

    def test_every_preset_link_exists(self, sync_db):
        seed_default_rbac(sync_db)

        role_names = {role.id: role.name for role in Role.query().all()}
        permission_names = {
            permission.id: permission.name for permission in Permission.query().all()
        }
        links = {
            (role_names[link.role_id], permission_names[link.permission_id])
            for link in RolePermission.query().all()
        }
        expected = {
            (role, permission)
            for role, permissions in DEFAULT_ROLE_PERMISSIONS.items()
            for permission in permissions
        }
        assert links == expected


class TestPresetDecisions:
    def test_super_admin_covers_any_resource_with_the_wildcard(self, sync_db):
        seed_default_rbac(sync_db)
        user = _user_with("super_admin", "root")
        checker = PermissionChecker()

        assert checker.can(user, "read", "anything.at.all") is True
        assert checker.can(user, "delete", "user.users") is True

    def test_instance_deny_still_wins_over_the_wildcard(self, sync_db):
        seed_default_rbac(sync_db)
        user = _user_with("super_admin", "root")
        blocked = Role(name="blocked", description="instance deny")
        blocked.save()
        deny = Permission(
            name="deny_42",
            resource="user.users",
            action="delete",
            effect="deny",
            instance_id="42",
        )
        deny.save()
        RolePermission(role_id=blocked.id, permission_id=deny.id).save()
        assign(user, blocked)

        checker = PermissionChecker()
        assert checker.can(user, "delete", "user.users", "42") is False
        assert checker.can(user, "delete", "user.users", "99") is True

    def test_identity_admin_manages_the_identity_domain(self, sync_db):
        seed_default_rbac(sync_db)
        user = _user_with("identity_admin", "operator")
        checker = PermissionChecker()

        assert checker.can(user, "write", "user.users") is True
        assert checker.can(user, "write", "user.groups") is True
        assert checker.can(user, "read", "user.audits") is True
        # The wildcard belongs to super_admin alone.
        assert checker.can(user, "read", "ghat.runs") is False

    def test_auditor_reads_without_writing(self, sync_db):
        seed_default_rbac(sync_db)
        user = _user_with("auditor", "reader")
        checker = PermissionChecker()

        assert checker.can(user, "read", "user.users") is True
        assert checker.can(user, "read", "user.audits") is True
        assert checker.can(user, "write", "user.users") is False

    def test_regular_user_is_self_service_only(self, sync_db):
        seed_default_rbac(sync_db)
        user = _user_with("user", "alice")
        checker = PermissionChecker()

        assert checker.can(user, "read", "user.self") is True
        assert checker.can(user, "write", "user.self") is True
        assert checker.can(user, "read", "user.users") is False

    def test_group_admin_capability_needs_a_relation_scope(self, sync_db):
        seed_default_rbac(sync_db)
        user = _user_with("group_admin", "lead")
        checker = PermissionChecker()

        # The capability comes from the role ...
        assert checker.can(user, "admin", "user.groups") is True
        # ... but the scope comes from the tuple, per group.
        assert checker.can_via_relation("user", str(user.id), "admin", "group", "42") is False

        checker.grant_relation("group", "42", "admin", "user", str(user.id))

        assert checker.can_via_relation("user", str(user.id), "admin", "group", "42") is True
        assert checker.can_via_relation("user", str(user.id), "admin", "group", "43") is False
