# tests/rhosocial/activerecord_test/rbac/test_rbac_base.py
"""Basic identity/RBAC model field / hierarchy tests (no DB needed)."""

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.user.models.identity.models import User, AsyncUser
from rhosocial.user_app.profile import UserInfo, AsyncUserInfo
from rhosocial.user.models.rbac.models import (
    Role, AsyncRole, Permission, AsyncPermission,
    UserRole, AsyncUserRole, RolePermission, AsyncRolePermission,
)
from rhosocial.user.models.rbac.groups import (
    Group, AsyncGroup, UserGroup, AsyncUserGroup,
    GroupRole, AsyncGroupRole,
)
from rhosocial.user.models.rbac.rebac import RelationTuple, AsyncRelationTuple
from rhosocial.user.models.rbac.audits import PermissionAudit, AsyncPermissionAudit


def test_models_inherit_correct_base():
    for cls in (User, UserInfo, Role, Permission, UserRole,
                RolePermission, Group, RelationTuple, PermissionAudit):
        assert issubclass(cls, ActiveRecord), cls


def test_async_models_inherit_correct_base():
    for cls in (AsyncUser, AsyncUserInfo, AsyncRole, AsyncPermission,
                AsyncUserRole, AsyncRolePermission, AsyncGroup,
                AsyncRelationTuple, AsyncPermissionAudit):
        assert issubclass(cls, AsyncActiveRecord), cls


def test_table_names():
    assert User.table_name() == "users"
    assert UserInfo.table_name() == "user_infos"
    assert Role.table_name() == "roles"
    assert Permission.table_name() == "permissions"
    assert UserRole.table_name() == "user_roles"
    assert RolePermission.table_name() == "role_permissions"
    assert Group.table_name() == "groups"


def test_user_is_minimal():
    """User carries identity only; attributes live in the profile table."""
    assert set(User.model_fields) == {
        "id", "created_at", "updated_at", "session_epoch"}


def test_user_info_fields():
    for f in ("user_id", "username", "email", "display_name", "status"):
        assert f in UserInfo.model_fields
    assert UserInfo.primary_key() == "user_id"
    assert UserInfo.pk_auto_generated() is False


def test_permission_instance_and_effect_fields():
    for f in ("instance_id", "effect", "condition"):
        assert f in Permission.model_fields
        assert f in AsyncPermission.model_fields


def test_join_tables_use_composite_pk():
    from helpers import make_role  # noqa: F401  (ensures helpers importable)
    assert UserRole.primary_key() == ("user_id", "role_id")
    assert RolePermission.primary_key() == ("role_id", "permission_id")
    assert UserGroup.primary_key() == ("user_id", "group_id")
    assert GroupRole.primary_key() == ("group_id", "role_id")
    assert RelationTuple.primary_key() == (
        "resource_type", "object_id", "relation",
        "subject_type", "subject_id")


def test_sync_async_pairs_symmetric():
    pairs = [
        (User, AsyncUser),
        (UserInfo, AsyncUserInfo),
        (Role, AsyncRole),
        (Permission, AsyncPermission),
        (UserRole, AsyncUserRole),
        (RolePermission, AsyncRolePermission),
        (Group, AsyncGroup),
        (UserGroup, AsyncUserGroup),
        (GroupRole, AsyncGroupRole),
        (RelationTuple, AsyncRelationTuple),
        (PermissionAudit, AsyncPermissionAudit),
    ]
    for sync_cls, async_cls in pairs:
        assert sync_cls.table_name() == async_cls.table_name()
        assert set(sync_cls.model_fields) == set(async_cls.model_fields)
