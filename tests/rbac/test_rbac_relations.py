# tests/rhosocial/activerecord_test/rbac/test_rbac_relations.py
"""Sync relation tests: descriptors, composite PKs, many-to-many loading.

Mirrored by test_rbac_relations_async.py.
"""

from rhosocial.activerecord.relation import HasMany, BelongsTo
from rhosocial.user.models.identity.models import User
from rhosocial.user.models.rbac.models import (
    Role,
    Permission,
    UserRole,
    RolePermission,
)
from rhosocial.user.models.rbac.groups import Group, UserGroup, GroupRole

from helpers import make_user, make_role, grant, assign


def test_role_has_role_permissions():
    assert isinstance(Role.__dict__.get("role_permissions"), HasMany)


def test_permission_has_role_permissions():
    assert isinstance(Permission.__dict__.get("role_permissions"), HasMany)


def test_user_is_minimal_subset():
    """Identity declares no reverse relations into rbac."""
    assert set(User.model_fields) == {"id", "created_at", "updated_at", "session_epoch"}
    assert "user_roles" not in User.__dict__


def test_join_tables_belong_to_both_ends():
    assert isinstance(UserRole.__dict__.get("role"), BelongsTo)
    assert isinstance(RolePermission.__dict__.get("permission"), BelongsTo)
    assert isinstance(UserGroup.__dict__.get("group"), BelongsTo)


def test_join_tables_use_composite_pk():
    assert UserRole.primary_key() == ("user_id", "role_id")
    assert RolePermission.primary_key() == ("role_id", "permission_id")
    assert GroupRole.primary_key() == ("group_id", "role_id")


class TestSyncRelations:

    def test_user_role_many_to_many(self, sync_db):
        u = make_user("alice")
        r = make_role("admin")
        assign(u, r)

        links = UserRole.query().where(UserRole.c.user_id == u.id).all()
        assert len(links) == 1
        assert links[0].role().name == "admin"

    def test_role_permission_many_to_many(self, sync_db):
        r = make_role("admin")
        grant(r, "doc", "read")

        links = RolePermission.query().where(RolePermission.c.role_id == r.id).all()
        assert len(links) == 1
        assert links[0].permission().resource == "doc"

    def test_group_self_reference(self, sync_db):
        parent = Group(name="parent")
        parent.save()
        child = Group(name="child", parent_id=parent.id)
        child.save()

        assert child.parent().name == "parent"
        assert [g.name for g in parent.children()] == ["child"]

    def test_user_group_many_to_many(self, sync_db):
        u = make_user("alice")
        g = Group(name="staff")
        g.save()
        UserGroup(user_id=u.id, group_id=g.id).save()

        links = UserGroup.query().where(UserGroup.c.user_id == u.id).all()
        assert links[0].group().name == "staff"

    def test_user_role_duplicate_prevented(self, sync_db):
        u = make_user("alice")
        r = make_role("admin")
        UserRole(user_id=u.id, role_id=r.id).save()
        try:
            UserRole(user_id=u.id, role_id=r.id).save()
        except Exception:
            pass
        rows = UserRole.query().where(UserRole.c.user_id == u.id).all()
        assert len(rows) == 1
