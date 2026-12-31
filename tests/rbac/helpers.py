# tests/rhosocial/activerecord_test/rbac/helpers.py
"""Shared test helpers that create users/roles/permissions in one call."""

from rhosocial.user_app.profile import (
    create_user, create_user_async, find_by_username,
)
from rhosocial.user.models.rbac.models import (
    Role, Permission, UserRole, RolePermission,
)


# --- identity ----------------------------------------------------------------

def make_user(username="alice", email=None, display_name=None,
              status="active"):
    email = email or f"{username}@example.io"
    return create_user(username, email, display_name=display_name,
                       status=status)


async def make_user_async(username="alice", email=None, display_name=None,
                          status="active"):
    email = email or f"{username}@example.io"
    return await create_user_async(username, email,
                                   display_name=display_name, status=status)


def lookup(username):
    return find_by_username(username)


# --- rbac --------------------------------------------------------------------

def make_role(name="admin", description=None):
    existing = Role.query().where(Role.c.name == name).all()
    if existing:
        return existing[0]
    r = Role(name=name, description=description)
    r.save()
    return r


def make_permission(name=None, resource="doc", action="read",
                    effect="allow", instance=None, condition=None):
    name = name or f"{action}_{resource}"
    existing = Permission.query().where(Permission.c.name == name).all()
    if existing:
        return existing[0]
    p = Permission(name=name, resource=resource, action=action,
                   effect=effect, instance_id=instance, condition=condition)
    p.save()
    return p


def grant(role, resource="doc", action="read", effect="allow",
          instance=None, condition=None, name=None):
    p = make_permission(name=name, resource=resource, action=action,
                        effect=effect, instance=instance,
                        condition=condition)
    exists = (RolePermission.query()
              .where(RolePermission.c.role_id == role.id)
              .where(RolePermission.c.permission_id == p.id)
              .all())
    if not exists:
        RolePermission(role_id=role.id, permission_id=p.id).save()
    return p


def assign(user, *roles):
    for r in roles:
        exists = (UserRole.query()
                  .where(UserRole.c.user_id == user.id)
                  .where(UserRole.c.role_id == r.id)
                  .all())
        if not exists:
            UserRole(user_id=user.id, role_id=r.id).save()


# --- async rbac helpers ------------------------------------------------------

async def make_role_async(name="admin", description=None):
    from rhosocial.user.models.rbac.models import AsyncRole
    existing = await AsyncRole.query().where(AsyncRole.c.name == name).all()
    if existing:
        return existing[0]
    r = AsyncRole(name=name, description=description)
    await r.save()
    return r


async def make_permission_async(name=None, resource="doc", action="read",
                                effect="allow", instance=None,
                                condition=None):
    from rhosocial.user.models.rbac.models import AsyncPermission
    name = name or f"{action}_{resource}"
    existing = await AsyncPermission.query().where(
        AsyncPermission.c.name == name).all()
    if existing:
        return existing[0]
    p = AsyncPermission(name=name, resource=resource, action=action,
                        effect=effect, instance_id=instance,
                        condition=condition)
    await p.save()
    return p


async def grant_async(role, resource="doc", action="read", effect="allow",
                      instance=None, condition=None, name=None):
    from rhosocial.user.models.rbac.models import AsyncRolePermission
    p = await make_permission_async(
        name=name, resource=resource, action=action, effect=effect,
        instance=instance, condition=condition)
    exists = (await AsyncRolePermission.query()
              .where(AsyncRolePermission.c.role_id == role.id)
              .where(AsyncRolePermission.c.permission_id == p.id)
              .all())
    if not exists:
        await AsyncRolePermission(role_id=role.id, permission_id=p.id).save()
    return p
