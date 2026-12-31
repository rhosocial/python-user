# tests/rbac/test_management_cleanup.py
"""Deleting a role or group removes the rows that point at it."""

from rhosocial.user.models.identity.models import User
from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup
from rhosocial.user.models.rbac.models import (
    Permission,
    Role,
    RolePermission,
    UserRole,
)
from rhosocial.user.models.rbac.rebac import RelationTuple
from rhosocial.user_app.management import delete_group, delete_role


def test_deleting_a_role_removes_every_link(sync_db):
    user = User()
    user.save()
    role = Role(name="temporary")
    role.save()
    permission = Permission(name="tmp_perm", resource="doc", action="read")
    permission.save()
    RolePermission(role_id=role.id, permission_id=permission.id).save()
    UserRole(user_id=user.id, role_id=role.id).save()
    group = Group(name="tmp-group")
    group.save()
    GroupRole(group_id=group.id, role_id=role.id).save()

    result = delete_role(role.id)

    assert result == {
        "role_id": role.id,
        "role_permissions": 1,
        "user_roles": 1,
        "group_roles": 1,
    }
    assert Role.find_one(role.id) is None
    assert UserRole.query().where(UserRole.c.role_id == role.id).all() == []
    assert RolePermission.query().where(RolePermission.c.role_id == role.id).all() == []
    assert GroupRole.query().where(GroupRole.c.role_id == role.id).all() == []


def test_the_super_admin_role_is_protected(sync_db):
    role = Role(name="super_admin")
    role.save()

    try:
        delete_role(role.id)
    except ValueError as exc:
        assert "protected" in str(exc)
    else:  # pragma: no cover - the guard must reject
        raise AssertionError("super_admin role was deleted")


def test_deleting_a_group_removes_members_roles_and_tuples(sync_db):
    user = User()
    user.save()
    group = Group(name="temporary-group")
    group.save()
    role = Role(name="temporary-group-role")
    role.save()
    UserGroup(user_id=user.id, group_id=group.id).save()
    GroupRole(group_id=group.id, role_id=role.id).save()
    RelationTuple(
        resource_type="group",
        object_id=str(group.id),
        relation="admin",
        subject_type="user",
        subject_id=str(user.id),
    ).save()

    result = delete_group(group.id)

    assert result == {
        "group_id": group.id,
        "user_groups": 1,
        "group_roles": 1,
        "relation_tuples": 1,
    }
    assert Group.find_one(group.id) is None
    assert UserGroup.query().where(UserGroup.c.group_id == group.id).all() == []
    assert GroupRole.query().where(GroupRole.c.group_id == group.id).all() == []
    assert RelationTuple.query().where(
        RelationTuple.c.object_id == str(group.id)
    ).all() == []


def test_a_group_with_children_cannot_be_deleted(sync_db):
    parent = Group(name="parent")
    parent.save()
    child = Group(name="child", parent_id=parent.id)
    child.save()

    try:
        delete_group(parent.id)
    except ValueError as exc:
        assert "children" in str(exc)
    else:  # pragma: no cover - the guard must reject
        raise AssertionError("group with children was deleted")
