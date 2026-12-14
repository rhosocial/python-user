# src/rhosocial/user/management.py
"""Protocol-free management operations over the identity and RBAC models.

A protocol adapter (REST / CLI / MCP / web) should call these functions
instead of composing ORM queries of its own: data-access decisions stay in
this library and the adapter only translates.  Every function returns plain,
JSON-friendly values.

Failure vocabulary, mapped by the adapter and never by this module:

- ``LookupError`` -- the addressed row does not exist;
- ``ValueError``  -- the request contradicts the current state (duplicate
                     name, missing profile row, unknown parent group, ...).

Sync and async twins follow the library convention: the async function of
``name`` is ``name_async``.
"""

from typing import Any, Dict, List, Optional

ACTIVE_STATUS = "active"
DISABLED_STATUS = "disabled"


def _page(rows: List[Any], limit: Optional[int], offset: int) -> List[Any]:
    if offset:
        rows = rows[offset:]
    if limit is not None:
        rows = rows[:limit]
    return rows


# =========================================================================
# Users
# =========================================================================


def _user_payload(user, info) -> Dict[str, Any]:
    return {
        "id": user.id,
        "username": info.username if info is not None else None,
        "email": info.email if info is not None else None,
        "display_name": info.display_name if info is not None else None,
        "status": info.status if info is not None else None,
    }


def _user_rows(users, infos) -> List[Dict[str, Any]]:
    by_user_id = {info.user_id: info for info in infos}
    rows = [_user_payload(user, by_user_id.get(user.id)) for user in users]
    rows.sort(key=lambda row: row["id"])
    return rows


def list_users(
    *,
    status: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Every user joined with its optional profile row, ordered by id."""
    from .identity.models import User
    from .identity.profile import UserInfo

    rows = _user_rows(User.query().all(), UserInfo.query().all())
    if status is not None:
        rows = [row for row in rows if row["status"] == status]
    return _page(rows, limit, offset)


async def list_users_async(
    *,
    status: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_users`."""
    from .identity.models import AsyncUser
    from .identity.profile import AsyncUserInfo

    users = await AsyncUser.query().all()
    infos = await AsyncUserInfo.query().all()
    rows = _user_rows(users, infos)
    if status is not None:
        rows = [row for row in rows if row["status"] == status]
    return _page(rows, limit, offset)


def get_user(user_id: int) -> Optional[Dict[str, Any]]:
    """One user with its profile, or ``None``."""
    from .identity.models import User
    from .identity.profile import user_info

    user = User.find_one(user_id)
    if user is None:
        return None
    return _user_payload(user, user_info(user))


async def get_user_async(user_id: int) -> Optional[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`get_user`."""
    from .identity.models import AsyncUser
    from .identity.profile import user_info_async

    user = await AsyncUser.find_one(user_id)
    if user is None:
        return None
    return _user_payload(user, await user_info_async(user))


def set_user_status(user_id: int, status: str) -> Dict[str, Any]:
    """Set a user's profile status (``active`` / ``disabled``)."""
    from .identity.models import User
    from .identity.profile import update_identity

    if status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = User.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    update_identity(user, status=status)
    return get_user(user_id)  # type: ignore[return-value]


async def set_user_status_async(user_id: int, status: str) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`set_user_status`."""
    from .identity.models import AsyncUser
    from .identity.profile import update_identity_async

    if status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = await AsyncUser.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    await update_identity_async(user, status=status)
    return await get_user_async(user_id)  # type: ignore[return-value]


# =========================================================================
# Groups (rbac.groups must be imported by the caller)
# =========================================================================


def _group_payload(group) -> Dict[str, Any]:
    return {"id": group.id, "name": group.name, "parent_id": group.parent_id}


def list_groups(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Every RBAC group, ordered by id."""
    from .rbac.groups import Group

    rows = [_group_payload(group) for group in Group.query().all()]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


async def list_groups_async(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_groups`."""
    from .rbac.groups import AsyncGroup

    rows = [_group_payload(group) for group in await AsyncGroup.query().all()]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


def create_group(name: str, parent_id: Optional[int] = None) -> Dict[str, Any]:
    """Create a group, optionally under a parent (RBAC1 inheritance)."""
    from .rbac.groups import Group

    if not name:
        raise ValueError("group name is required")
    if Group.query().where(Group.c.name == name).all():
        raise ValueError(f"group {name!r} already exists")
    if parent_id is not None and Group.find_one(parent_id) is None:
        raise LookupError(f"parent group {parent_id} not found")
    group = Group(name=name, parent_id=parent_id)
    group.save()
    return _group_payload(group)


async def create_group_async(name: str, parent_id: Optional[int] = None) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`create_group`."""
    from .rbac.groups import AsyncGroup

    if not name:
        raise ValueError("group name is required")
    if await AsyncGroup.query().where(AsyncGroup.c.name == name).all():
        raise ValueError(f"group {name!r} already exists")
    if parent_id is not None and await AsyncGroup.find_one(parent_id) is None:
        raise LookupError(f"parent group {parent_id} not found")
    group = AsyncGroup(name=name, parent_id=parent_id)
    await group.save()
    return _group_payload(group)


# =========================================================================
# Role assignment
# =========================================================================


def assign_role(user_id: int, role_id: int) -> Dict[str, Any]:
    """Assign a role to a user; ``created`` is 0 when it was already assigned."""
    from .identity.models import User
    from .rbac.checker import PermissionChecker
    from .rbac.models import Role

    if User.find_one(user_id) is None:
        raise LookupError(f"user {user_id} not found")
    if Role.find_one(role_id) is None:
        raise LookupError(f"role {role_id} not found")
    created = PermissionChecker().assign_roles_to_users([user_id], [role_id])
    return {"user_id": user_id, "role_id": role_id, "created": created}


async def assign_role_async(user_id: int, role_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`assign_role`."""
    from .identity.models import AsyncUser
    from .rbac.checker import AsyncPermissionChecker
    from .rbac.models import AsyncRole

    if await AsyncUser.find_one(user_id) is None:
        raise LookupError(f"user {user_id} not found")
    if await AsyncRole.find_one(role_id) is None:
        raise LookupError(f"role {role_id} not found")
    created = await AsyncPermissionChecker().assign_roles_to_users([user_id], [role_id])
    return {"user_id": user_id, "role_id": role_id, "created": created}


def revoke_role(user_id: int, role_id: int) -> Dict[str, Any]:
    """Revoke a role from a user; ``removed`` is 0 when it was not assigned."""
    from .rbac.checker import PermissionChecker

    removed = PermissionChecker().revoke_role(user_id, role_id)
    return {"user_id": user_id, "role_id": role_id, "removed": removed}


async def revoke_role_async(user_id: int, role_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`revoke_role`."""
    from .rbac.checker import AsyncPermissionChecker

    removed = await AsyncPermissionChecker().revoke_role(user_id, role_id)
    return {"user_id": user_id, "role_id": role_id, "removed": removed}


# =========================================================================
# Permissions and decision audits (read-only)
# =========================================================================


def _permission_payload(permission) -> Dict[str, Any]:
    return {
        "id": permission.id,
        "name": permission.name,
        "resource": permission.resource,
        "action": permission.action,
        "effect": permission.effect,
        "instance_id": permission.instance_id,
        "condition": permission.condition,
    }


def list_permissions(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Every RBAC permission, ordered by id."""
    from .rbac.models import Permission

    rows = [_permission_payload(permission) for permission in Permission.query().all()]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


async def list_permissions_async(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_permissions`."""
    from .rbac.models import AsyncPermission

    rows = [_permission_payload(permission) for permission in await AsyncPermission.query().all()]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


def _audit_payload(audit) -> Dict[str, Any]:
    return {
        "id": audit.id,
        "user_id": audit.user_id,
        "action": audit.action,
        "resource": audit.resource,
        "instance_id": audit.instance_id,
        "allowed": audit.allowed,
        "reason": audit.reason,
    }


def list_permission_audits(
    *,
    user_id: Optional[int] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Recorded permission decisions, ordered by id."""
    from .rbac.audits import PermissionAudit

    rows = [_audit_payload(audit) for audit in PermissionAudit.query().all()]
    rows.sort(key=lambda row: row["id"])
    if user_id is not None:
        rows = [row for row in rows if row["user_id"] == user_id]
    return _page(rows, limit, offset)


async def list_permission_audits_async(
    *,
    user_id: Optional[int] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_permission_audits`."""
    from .rbac.audits import AsyncPermissionAudit

    rows = [_audit_payload(audit) for audit in await AsyncPermissionAudit.query().all()]
    rows.sort(key=lambda row: row["id"])
    if user_id is not None:
        rows = [row for row in rows if row["user_id"] == user_id]
    return _page(rows, limit, offset)


__all__ = [
    "ACTIVE_STATUS",
    "DISABLED_STATUS",
    "list_users",
    "list_users_async",
    "get_user",
    "get_user_async",
    "set_user_status",
    "set_user_status_async",
    "list_groups",
    "list_groups_async",
    "create_group",
    "create_group_async",
    "assign_role",
    "assign_role_async",
    "revoke_role",
    "revoke_role_async",
    "list_permissions",
    "list_permissions_async",
    "list_permission_audits",
    "list_permission_audits_async",
]
