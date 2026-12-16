# tests/rbac/test_foreign_keys.py
"""The database, not only the management procedure, keeps grants consistent.

``delete_role`` cleans up by hand, but anyone holding a model can call
``delete()`` directly. These tests pin the constraints that make the same
deletion safe on the data layer: joins cascade with their parent, a group with
children cannot vanish, and audit rows survive the account they describe.
"""

from __future__ import annotations

import pytest
from rhosocial.activerecord.backend.errors import IntegrityError

from rhosocial.user.identity.models import User
from rhosocial.user.rbac.audits import PermissionAudit
from rhosocial.user.rbac.groups import Group, GroupRole, UserGroup
from rhosocial.user.rbac.models import Role, UserRole


def _fks(backend, table: str):
    return backend.introspector.list_foreign_keys(table)


def _shape(backend, table: str):
    return {
        (
            tuple(fk.columns),
            fk.referenced_table,
            tuple(fk.referenced_columns),
            fk.on_delete.value,
        )
        for fk in _fks(backend, table)
    }


def test_join_tables_cascade_with_the_row_they_point_at(sync_db):
    assert _shape(sync_db, "user_roles") >= {
        (("user_id",), "users", ("id",), "CASCADE"),
        (("role_id",), "roles", ("id",), "CASCADE"),
    }
    assert _shape(sync_db, "role_permissions") >= {
        (("role_id",), "roles", ("id",), "CASCADE"),
        (("permission_id",), "permissions", ("id",), "CASCADE"),
    }
    assert _shape(sync_db, "user_groups") >= {
        (("user_id",), "users", ("id",), "CASCADE"),
        (("group_id",), "groups", ("id",), "CASCADE"),
    }
    assert _shape(sync_db, "group_roles") >= {
        (("group_id",), "groups", ("id",), "CASCADE"),
        (("role_id",), "roles", ("id",), "CASCADE"),
    }


def test_a_deleted_role_takes_its_grants_with_it(sync_db):
    """The direct ORM path the management procedure cannot intercept."""
    user = User()
    user.save()
    role = Role(name="cascade-demo")
    role.save()
    UserRole(user_id=user.id, role_id=role.id).save()

    role.delete()

    assert UserRole.query().where(UserRole.c.role_id == role.id).all() == []


def test_a_parent_group_cannot_disappear_under_its_children(sync_db):
    parent = Group(name="parent")
    parent.save()
    child = Group(name="child", parent_id=parent.id)
    child.save()

    # The model refuses with a readable error; the bulk path is stopped by the
    # database, which is what protects callers that bypass the model.
    with pytest.raises(ValueError, match="children"):
        parent.delete()
    with pytest.raises(IntegrityError):
        Group.query().where(Group.c.id == parent.id).delete_all()


def test_group_joins_disappear_with_the_group(sync_db):
    user = User()
    user.save()
    group = Group(name="doomed")
    group.save()
    role = Role(name="doomed-role")
    role.save()
    UserGroup(user_id=user.id, group_id=group.id).save()
    GroupRole(group_id=group.id, role_id=role.id).save()

    group.delete()

    assert UserGroup.query().where(UserGroup.c.group_id == group.id).all() == []
    assert GroupRole.query().where(GroupRole.c.group_id == group.id).all() == []


def test_the_audit_row_outlives_the_account(sync_db):
    user = User()
    user.save()
    audit = PermissionAudit(
        user_id=user.id, action="read", resource="report", allowed=True
    )
    audit.save()

    user.delete()

    kept = PermissionAudit.find_one(audit.id)
    assert kept is not None
    assert kept.user_id is None


def test_every_declared_foreign_key_is_in_the_database(sync_db):
    from rhosocial.user._ddl import foreign_key_specs
    from rhosocial.user.schema import all_sources

    for model in all_sources():
        for column, (table, target, action) in foreign_key_specs(model).items():
            assert (
                (column,),
                table,
                (target,),
                action.upper(),
            ) in _shape(sync_db, model.table_name()), (
                f"{model.__name__}.{column} has no declared foreign key"
            )
