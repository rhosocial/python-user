# apps/user_app/src/rhosocial/user_app/management.py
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

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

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
    from rhosocial.user.models.identity.models import User
    from .profile import UserInfo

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
    from rhosocial.user.models.identity.models import AsyncUser
    from .profile import AsyncUserInfo

    users = await AsyncUser.query().all()
    infos = await AsyncUserInfo.query().all()
    rows = _user_rows(users, infos)
    if status is not None:
        rows = [row for row in rows if row["status"] == status]
    return _page(rows, limit, offset)


def get_user(user_id: int) -> Optional[Dict[str, Any]]:
    """One user with its profile, or ``None``."""
    from rhosocial.user.models.identity.models import User
    from .profile import user_info

    user = User.find_one(user_id)
    if user is None:
        return None
    return _user_payload(user, user_info(user))


async def get_user_async(user_id: int) -> Optional[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`get_user`."""
    from rhosocial.user.models.identity.models import AsyncUser
    from .profile import user_info_async

    user = await AsyncUser.find_one(user_id)
    if user is None:
        return None
    return _user_payload(user, await user_info_async(user))



SUPER_ADMIN_ROLE = "super_admin"


def _super_admin_user_ids() -> set:
    """Active users that hold the super_admin role, directly or via a group."""
    from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup
    from rhosocial.user.models.rbac.models import Role, UserRole
    from .profile import UserInfo

    role = Role.query().where(Role.c.name == SUPER_ADMIN_ROLE).all()
    if not role:
        return set()
    role_id = role[0].id
    user_ids = {
        link.user_id
        for link in UserRole.query().where(UserRole.c.role_id == role_id).all()
    }
    group_role_ids = {
        link.group_id
        for link in GroupRole.query().where(GroupRole.c.role_id == role_id).all()
    }
    if group_role_ids:
        parent_of = {group.id: group.parent_id for group in Group.query().all()}
        for membership in UserGroup.query().all():
            seen = set()
            stack = [membership.group_id]
            while stack:
                group_id = stack.pop()
                if group_id in seen:
                    continue
                seen.add(group_id)
                if group_id in group_role_ids:
                    user_ids.add(membership.user_id)
                    break
                parent_id = parent_of.get(group_id)
                if parent_id is not None:
                    stack.append(parent_id)
    active = {
        row.user_id
        for row in UserInfo.query().where(UserInfo.c.status == ACTIVE_STATUS).all()
    }
    return user_ids & active


async def _super_admin_user_ids_async() -> set:
    """Asynchronous counterpart of :func:`_super_admin_user_ids`."""
    from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncGroupRole, AsyncUserGroup
    from rhosocial.user.models.rbac.models import AsyncRole, AsyncUserRole
    from .profile import AsyncUserInfo

    role = await AsyncRole.query().where(AsyncRole.c.name == SUPER_ADMIN_ROLE).all()
    if not role:
        return set()
    role_id = role[0].id
    user_ids = {
        link.user_id
        for link in await (
            AsyncUserRole.query().where(AsyncUserRole.c.role_id == role_id).all()
        )
    }
    group_role_ids = {
        link.group_id
        for link in await (
            AsyncGroupRole.query().where(AsyncGroupRole.c.role_id == role_id).all()
        )
    }
    if group_role_ids:
        parent_of = {group.id: group.parent_id for group in await AsyncGroup.query().all()}
        for membership in await AsyncUserGroup.query().all():
            seen = set()
            stack = [membership.group_id]
            while stack:
                group_id = stack.pop()
                if group_id in seen:
                    continue
                seen.add(group_id)
                if group_id in group_role_ids:
                    user_ids.add(membership.user_id)
                    break
                parent_id = parent_of.get(group_id)
                if parent_id is not None:
                    stack.append(parent_id)
    active = {
        row.user_id
        for row in await (
            AsyncUserInfo.query().where(AsyncUserInfo.c.status == ACTIVE_STATUS).all()
        )
    }
    return user_ids & active


def _ensure_not_last_super_admin(user_id: int, role_id: Optional[int] = None) -> None:
    from rhosocial.user.models.rbac.models import Role

    if role_id is not None:
        role = Role.find_one(role_id)
        if role is None or role.name != SUPER_ADMIN_ROLE:
            return
    active = _super_admin_user_ids()
    if user_id in active and len(active) <= 1:
        raise ValueError("cannot remove the last active super_admin")


async def _ensure_not_last_super_admin_async(
    user_id: int, role_id: Optional[int] = None
) -> None:
    from rhosocial.user.models.rbac.models import AsyncRole

    if role_id is not None:
        role = await AsyncRole.find_one(role_id)
        if role is None or role.name != SUPER_ADMIN_ROLE:
            return
    active = await _super_admin_user_ids_async()
    if user_id in active and len(active) <= 1:
        raise ValueError("cannot remove the last active super_admin")



def _sync_keycloak_status(user_id: int, status: str) -> None:
    from .keycloak_admin import apply_enabled_sync

    if status == DISABLED_STATUS:
        apply_enabled_sync(user_id, False)
    elif status == ACTIVE_STATUS:
        apply_enabled_sync(user_id, True)


async def _sync_keycloak_status_async(user_id: int, status: str) -> None:
    from .keycloak_admin import apply_enabled_async

    if status == DISABLED_STATUS:
        await apply_enabled_async(user_id, False)
    elif status == ACTIVE_STATUS:
        await apply_enabled_async(user_id, True)



def _sync_tracker_status(user_id: int, status: str) -> None:
    from .directory_sync import TrackerSyncError, sync_status_sync

    try:
        sync_status_sync(user_id, status == DISABLED_STATUS)
    except TrackerSyncError as exc:
        logger.warning("tracker directory sync failed: %s", exc)


async def _sync_tracker_status_async(user_id: int, status: str) -> None:
    from .directory_sync import TrackerSyncError, sync_status_async

    try:
        await sync_status_async(user_id, status == DISABLED_STATUS)
    except TrackerSyncError as exc:
        logger.warning("tracker directory sync failed: %s", exc)



def _bump_epoch() -> None:
    from .epoch import bump_epoch

    bump_epoch()


async def _bump_epoch_async() -> None:
    from .epoch import bump_epoch_async

    await bump_epoch_async()


def set_user_status(user_id: int, status: str) -> Dict[str, Any]:
    """Set a user's profile status (``active`` / ``disabled``)."""
    from rhosocial.user.models.identity.models import User
    from .profile import set_profile_status

    if status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = User.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status == DISABLED_STATUS:
        _ensure_not_last_super_admin(user_id)
    _sync_keycloak_status(user_id, status)
    # The status write and the session-epoch bump share one transaction, on
    # every transition: disabling revokes outstanding cookies, and enabling
    # again must not revalidate them.
    set_profile_status(user, status)
    _sync_tracker_status(user_id, status)
    _bump_epoch()
    return get_user(user_id)  # type: ignore[return-value]


async def set_user_status_async(user_id: int, status: str) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`set_user_status`."""
    from rhosocial.user.models.identity.models import AsyncUser
    from .profile import set_profile_status_async

    if status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = await AsyncUser.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status == DISABLED_STATUS:
        await _ensure_not_last_super_admin_async(user_id)
    await _sync_keycloak_status_async(user_id, status)
    await set_profile_status_async(user, status)
    await _sync_tracker_status_async(user_id, status)
    await _bump_epoch_async()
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
    from rhosocial.user.models.rbac.groups import Group

    rows = [_group_payload(group) for group in Group.query().all()]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


async def list_groups_async(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_groups`."""
    from rhosocial.user.models.rbac.groups import AsyncGroup

    rows = [_group_payload(group) for group in await AsyncGroup.query().all()]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


def create_group(name: str, parent_id: Optional[int] = None) -> Dict[str, Any]:
    """Create a group, optionally under a parent (RBAC1 inheritance)."""
    from rhosocial.user.models.rbac.groups import Group

    if not name:
        raise ValueError("group name is required")
    if Group.query().where(Group.c.name == name).all():
        raise ValueError(f"group {name!r} already exists")
    if parent_id is not None and Group.find_one(parent_id) is None:
        raise LookupError(f"parent group {parent_id} not found")
    group = Group(name=name, parent_id=parent_id)
    group.save()
    _bump_epoch()
    return _group_payload(group)


async def create_group_async(name: str, parent_id: Optional[int] = None) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`create_group`."""
    from rhosocial.user.models.rbac.groups import AsyncGroup

    if not name:
        raise ValueError("group name is required")
    if await AsyncGroup.query().where(AsyncGroup.c.name == name).all():
        raise ValueError(f"group {name!r} already exists")
    if parent_id is not None and await AsyncGroup.find_one(parent_id) is None:
        raise LookupError(f"parent group {parent_id} not found")
    group = AsyncGroup(name=name, parent_id=parent_id)
    await group.save()
    await _bump_epoch_async()
    return _group_payload(group)


# =========================================================================
# Role assignment
# =========================================================================


def assign_role(user_id: int, role_id: int) -> Dict[str, Any]:
    """Assign a role to a user; ``created`` is 0 when it was already assigned."""
    from rhosocial.user.models.identity.models import User
    from rhosocial.user.rbac.checker import PermissionChecker
    from rhosocial.user.models.rbac.models import Role

    if User.find_one(user_id) is None:
        raise LookupError(f"user {user_id} not found")
    if Role.find_one(role_id) is None:
        raise LookupError(f"role {role_id} not found")
    created = PermissionChecker().assign_roles_to_users([user_id], [role_id])
    _bump_epoch()
    return {"user_id": user_id, "role_id": role_id, "created": created}


async def assign_role_async(user_id: int, role_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`assign_role`."""
    from rhosocial.user.models.identity.models import AsyncUser
    from rhosocial.user.rbac.checker import AsyncPermissionChecker
    from rhosocial.user.models.rbac.models import AsyncRole

    if await AsyncUser.find_one(user_id) is None:
        raise LookupError(f"user {user_id} not found")
    if await AsyncRole.find_one(role_id) is None:
        raise LookupError(f"role {role_id} not found")
    created = await AsyncPermissionChecker().assign_roles_to_users([user_id], [role_id])
    await _bump_epoch_async()
    return {"user_id": user_id, "role_id": role_id, "created": created}


def revoke_role(user_id: int, role_id: int) -> Dict[str, Any]:
    """Revoke a role from a user; ``removed`` is 0 when it was not assigned."""
    from rhosocial.user.rbac.checker import PermissionChecker

    _ensure_not_last_super_admin(user_id, role_id)
    removed = PermissionChecker().revoke_role(user_id, role_id)
    _bump_epoch()
    return {"user_id": user_id, "role_id": role_id, "removed": removed}


async def revoke_role_async(user_id: int, role_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`revoke_role`."""
    from rhosocial.user.rbac.checker import AsyncPermissionChecker

    await _ensure_not_last_super_admin_async(user_id, role_id)
    removed = await AsyncPermissionChecker().revoke_role(user_id, role_id)
    await _bump_epoch_async()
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
    from rhosocial.user.models.rbac.models import Permission

    rows = [_permission_payload(permission) for permission in Permission.query().all()]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


async def list_permissions_async(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_permissions`."""
    from rhosocial.user.models.rbac.models import AsyncPermission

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
    from rhosocial.user.models.rbac.audits import PermissionAudit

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
    from rhosocial.user.models.rbac.audits import AsyncPermissionAudit

    rows = [_audit_payload(audit) for audit in await AsyncPermissionAudit.query().all()]
    rows.sort(key=lambda row: row["id"])
    if user_id is not None:
        rows = [row for row in rows if row["user_id"] == user_id]
    return _page(rows, limit, offset)


def _role_payload(role, permissions: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description,
        "permissions": permissions,
    }


def _role_permissions(
    role_ids: List[int], role_permissions, permissions
) -> Dict[int, List[Dict[str, Any]]]:
    by_id = {permission.id: permission for permission in permissions}
    out: Dict[int, List[Dict[str, Any]]] = {}
    for link in role_permissions:
        if link.role_id not in role_ids:
            continue
        permission = by_id.get(link.permission_id)
        if permission is not None:
            out.setdefault(link.role_id, []).append(_permission_payload(permission))
    return out


def list_roles(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Every role with the permission names it carries, ordered by id."""
    from rhosocial.user.models.rbac.models import Permission, Role, RolePermission

    roles = Role.query().all()
    role_ids = [role.id for role in roles]
    links = RolePermission.query().all()
    permissions = Permission.query().all()
    by_role = _role_permissions(role_ids, links, permissions)
    rows = [_role_payload(role, by_role.get(role.id, [])) for role in roles]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


async def list_roles_async(
    *,
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_roles`."""
    from rhosocial.user.models.rbac.models import AsyncPermission, AsyncRole, AsyncRolePermission

    roles = await AsyncRole.query().all()
    role_ids = [role.id for role in roles]
    links = await AsyncRolePermission.query().all()
    permissions = await AsyncPermission.query().all()
    by_role = _role_permissions(role_ids, links, permissions)
    rows = [_role_payload(role, by_role.get(role.id, [])) for role in roles]
    rows.sort(key=lambda row: row["id"])
    return _page(rows, limit, offset)


def list_user_roles(user_id: int) -> List[Dict[str, Any]]:
    """The roles directly assigned to *user_id*."""
    from rhosocial.user.models.rbac.models import Role, UserRole

    role_ids = [
        link.role_id for link in UserRole.query().where(UserRole.c.user_id == user_id).all()
    ]
    if not role_ids:
        return []
    roles = Role.query().where(Role.c.id.in_(role_ids)).all()
    rows = [{"id": role.id, "name": role.name, "description": role.description} for role in roles]
    rows.sort(key=lambda row: row["id"])
    return rows


async def list_user_roles_async(user_id: int) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_user_roles`."""
    from rhosocial.user.models.rbac.models import AsyncRole, AsyncUserRole

    links = await AsyncUserRole.query().where(AsyncUserRole.c.user_id == user_id).all()
    role_ids = [link.role_id for link in links]
    if not role_ids:
        return []
    roles = await AsyncRole.query().where(AsyncRole.c.id.in_(role_ids)).all()
    rows = [{"id": role.id, "name": role.name, "description": role.description} for role in roles]
    rows.sort(key=lambda row: row["id"])
    return rows


def list_user_groups(user_id: int) -> List[Dict[str, Any]]:
    """The groups *user_id* belongs to."""
    from rhosocial.user.models.rbac.groups import Group, UserGroup

    group_ids = [
        link.group_id
        for link in UserGroup.query().where(UserGroup.c.user_id == user_id).all()
    ]
    if not group_ids:
        return []
    groups = Group.query().where(Group.c.id.in_(group_ids)).all()
    rows = [_group_payload(group) for group in groups]
    rows.sort(key=lambda row: row["id"])
    return rows


async def list_user_groups_async(user_id: int) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_user_groups`."""
    from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncUserGroup

    links = await AsyncUserGroup.query().where(AsyncUserGroup.c.user_id == user_id).all()
    group_ids = [link.group_id for link in links]
    if not group_ids:
        return []
    groups = await AsyncGroup.query().where(AsyncGroup.c.id.in_(group_ids)).all()
    rows = [_group_payload(group) for group in groups]
    rows.sort(key=lambda row: row["id"])
    return rows


def list_group_members(group_id: int) -> List[Dict[str, Any]]:
    """The users belonging to *group_id*."""
    from rhosocial.user.models.rbac.groups import UserGroup

    user_ids = [
        link.user_id
        for link in UserGroup.query().where(UserGroup.c.group_id == group_id).all()
    ]
    if not user_ids:
        return []
    from rhosocial.user.models.identity.models import User
    from .profile import UserInfo

    users = User.query().where(User.c.id.in_(user_ids)).all()
    infos = UserInfo.query().where(UserInfo.c.user_id.in_(user_ids)).all()
    return _user_rows(users, infos)


async def list_group_members_async(group_id: int) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_group_members`."""
    from rhosocial.user.models.rbac.groups import AsyncUserGroup

    links = await AsyncUserGroup.query().where(AsyncUserGroup.c.group_id == group_id).all()
    user_ids = [link.user_id for link in links]
    if not user_ids:
        return []
    from rhosocial.user.models.identity.models import AsyncUser
    from .profile import AsyncUserInfo

    users = await AsyncUser.query().where(AsyncUser.c.id.in_(user_ids)).all()
    infos = await AsyncUserInfo.query().where(AsyncUserInfo.c.user_id.in_(user_ids)).all()
    return _user_rows(users, infos)


def list_group_roles(group_id: int) -> List[Dict[str, Any]]:
    """The roles attached to *group_id* (members inherit them)."""
    from rhosocial.user.models.rbac.groups import GroupRole
    from rhosocial.user.models.rbac.models import Role

    role_ids = [
        link.role_id
        for link in GroupRole.query().where(GroupRole.c.group_id == group_id).all()
    ]
    if not role_ids:
        return []
    roles = Role.query().where(Role.c.id.in_(role_ids)).all()
    rows = [{"id": role.id, "name": role.name, "description": role.description} for role in roles]
    rows.sort(key=lambda row: row["id"])
    return rows


async def list_group_roles_async(group_id: int) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_group_roles`."""
    from rhosocial.user.models.rbac.groups import AsyncGroupRole
    from rhosocial.user.models.rbac.models import AsyncRole

    links = await AsyncGroupRole.query().where(AsyncGroupRole.c.group_id == group_id).all()
    role_ids = [link.role_id for link in links]
    if not role_ids:
        return []
    roles = await AsyncRole.query().where(AsyncRole.c.id.in_(role_ids)).all()
    rows = [{"id": role.id, "name": role.name, "description": role.description} for role in roles]
    rows.sort(key=lambda row: row["id"])
    return rows


def _identity_payload(identity) -> Dict[str, Any]:
    return {
        "id": identity.id,
        "provider": identity.provider,
        "subject": identity.subject,
        "display_name": identity.display_name,
    }


def list_user_identities(user_id: int) -> List[Dict[str, Any]]:
    """The external identities linked to *user_id*."""
    from rhosocial.user.models.identity.federation import ExternalIdentity

    rows = [
        _identity_payload(identity)
        for identity in ExternalIdentity.query()
        .where(ExternalIdentity.c.user_id == user_id)
        .all()
    ]
    rows.sort(key=lambda row: row["id"])
    return rows


async def list_user_identities_async(user_id: int) -> List[Dict[str, Any]]:
    """Asynchronous counterpart of :func:`list_user_identities`."""
    from rhosocial.user.models.identity.federation import AsyncExternalIdentity

    identities = await AsyncExternalIdentity.query().where(
        AsyncExternalIdentity.c.user_id == user_id
    ).all()
    rows = [_identity_payload(identity) for identity in identities]
    rows.sort(key=lambda row: row["id"])
    return rows


def update_user_profile(
    user_id: int,
    *,
    username: Optional[str] = None,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    """Update profile attributes; ``None`` leaves a field unchanged.

    ``status`` is a transition, not an attribute: it bumps the account's
    session epoch when the value changes (either direction).
    """
    from rhosocial.user.models.identity.models import User
    from .profile import update_identity

    if status is not None and status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = User.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status is not None:
        if status == DISABLED_STATUS:
            _ensure_not_last_super_admin(user_id)
        _sync_keycloak_status(user_id, status)
    update_identity(
        user,
        username=username,
        email=email,
        display_name=display_name,
        status=status,
    )
    # ``status`` is a transition: update_identity bumps the session epoch in
    # the same transaction, whatever the direction.  Nothing to bump here.
    if status is not None:
        _sync_tracker_status(user_id, status)
    _bump_epoch()
    return get_user(user_id)  # type: ignore[return-value]


async def update_user_profile_async(
    user_id: int,
    *,
    username: Optional[str] = None,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`update_user_profile`."""
    from rhosocial.user.models.identity.models import AsyncUser
    from .profile import update_identity_async

    if status is not None and status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = await AsyncUser.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status is not None:
        if status == DISABLED_STATUS:
            await _ensure_not_last_super_admin_async(user_id)
        await _sync_keycloak_status_async(user_id, status)
    await update_identity_async(
        user,
        username=username,
        email=email,
        display_name=display_name,
        status=status,
    )
    if status is not None:
        await _sync_tracker_status_async(user_id, status)
    await _bump_epoch_async()
    return await get_user_async(user_id)  # type: ignore[return-value]


def add_group_member(user_id: int, group_id: int) -> Dict[str, Any]:
    """Add a user to a group; ``created`` is 0 when already a member."""
    from rhosocial.user.models.identity.models import User
    from rhosocial.user.models.rbac.groups import Group, UserGroup

    if User.find_one(user_id) is None:
        raise LookupError(f"user {user_id} not found")
    if Group.find_one(group_id) is None:
        raise LookupError(f"group {group_id} not found")
    existing = (
        UserGroup.query()
        .where(UserGroup.c.user_id == user_id)
        .where(UserGroup.c.group_id == group_id)
        .all()
    )
    if existing:
        return {"user_id": user_id, "group_id": group_id, "created": 0}
    UserGroup(user_id=user_id, group_id=group_id).save()
    _bump_epoch()
    return {"user_id": user_id, "group_id": group_id, "created": 1}


async def add_group_member_async(user_id: int, group_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`add_group_member`."""
    from rhosocial.user.models.identity.models import AsyncUser
    from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncUserGroup

    if await AsyncUser.find_one(user_id) is None:
        raise LookupError(f"user {user_id} not found")
    if await AsyncGroup.find_one(group_id) is None:
        raise LookupError(f"group {group_id} not found")
    existing = await (
        AsyncUserGroup.query()
        .where(AsyncUserGroup.c.user_id == user_id)
        .where(AsyncUserGroup.c.group_id == group_id)
        .all()
    )
    if existing:
        return {"user_id": user_id, "group_id": group_id, "created": 0}
    await AsyncUserGroup(user_id=user_id, group_id=group_id).save()
    await _bump_epoch_async()
    return {"user_id": user_id, "group_id": group_id, "created": 1}


def remove_group_member(user_id: int, group_id: int) -> Dict[str, Any]:
    """Remove a user from a group; ``removed`` is 0 when not a member."""
    from rhosocial.user.models.rbac.groups import UserGroup

    rows = (
        UserGroup.query()
        .where(UserGroup.c.user_id == user_id)
        .where(UserGroup.c.group_id == group_id)
        .all()
    )
    for row in rows:
        row.delete()
    _bump_epoch()
    return {"user_id": user_id, "group_id": group_id, "removed": len(rows)}


async def remove_group_member_async(user_id: int, group_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`remove_group_member`."""
    from rhosocial.user.models.rbac.groups import AsyncUserGroup

    rows = await (
        AsyncUserGroup.query()
        .where(AsyncUserGroup.c.user_id == user_id)
        .where(AsyncUserGroup.c.group_id == group_id)
        .all()
    )
    for row in rows:
        await row.delete()
    await _bump_epoch_async()
    return {"user_id": user_id, "group_id": group_id, "removed": len(rows)}



def delete_role(role_id: int) -> Dict[str, Any]:
    """Delete a role and every link that points at it, in one transaction."""
    from rhosocial.user.models.rbac.groups import GroupRole
    from rhosocial.user.models.rbac.models import Role, RolePermission, UserRole

    role = Role.find_one(role_id)
    if role is None:
        raise LookupError(f"role {role_id} not found")
    if role.name == SUPER_ADMIN_ROLE:
        raise ValueError("the super_admin role is protected")
    backend = Role.backend()
    with backend.transaction():
        permissions = RolePermission.query().where(
            RolePermission.c.role_id == role_id
        ).delete_all()
        users = UserRole.query().where(UserRole.c.role_id == role_id).delete_all()
        groups = GroupRole.query().where(GroupRole.c.role_id == role_id).delete_all()
        role.delete()
    _bump_epoch()
    return {
        "role_id": role_id,
        "role_permissions": permissions,
        "user_roles": users,
        "group_roles": groups,
    }


async def delete_role_async(role_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`delete_role`."""
    from rhosocial.user.models.rbac.groups import AsyncGroupRole
    from rhosocial.user.models.rbac.models import (
        AsyncRole,
        AsyncRolePermission,
        AsyncUserRole,
    )

    role = await AsyncRole.find_one(role_id)
    if role is None:
        raise LookupError(f"role {role_id} not found")
    if role.name == SUPER_ADMIN_ROLE:
        raise ValueError("the super_admin role is protected")
    backend = AsyncRole.backend()
    async with backend.transaction():
        permissions = await (
            AsyncRolePermission.query()
            .where(AsyncRolePermission.c.role_id == role_id)
            .delete_all()
        )
        users = await (
            AsyncUserRole.query().where(AsyncUserRole.c.role_id == role_id).delete_all()
        )
        groups = await (
            AsyncGroupRole.query().where(AsyncGroupRole.c.role_id == role_id).delete_all()
        )
        await role.delete()
    await _bump_epoch_async()
    return {
        "role_id": role_id,
        "role_permissions": permissions,
        "user_roles": users,
        "group_roles": groups,
    }


def delete_group(group_id: int) -> Dict[str, Any]:
    """Delete an empty group and its links; refuse when it has children."""
    from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup
    from rhosocial.user.models.rbac.rebac import RelationTuple

    group = Group.find_one(group_id)
    if group is None:
        raise LookupError(f"group {group_id} not found")
    if Group.query().where(Group.c.parent_id == group_id).all():
        raise ValueError("group has children; delete or move them first")
    backend = Group.backend()
    with backend.transaction():
        members = UserGroup.query().where(UserGroup.c.group_id == group_id).delete_all()
        roles = GroupRole.query().where(GroupRole.c.group_id == group_id).delete_all()
        tuples = (
            RelationTuple.query()
            .where(RelationTuple.c.resource_type == "group")
            .where(RelationTuple.c.object_id == str(group_id))
            .delete_all()
        )
        group.delete()
    _bump_epoch()
    return {
        "group_id": group_id,
        "user_groups": members,
        "group_roles": roles,
        "relation_tuples": tuples,
    }


async def delete_group_async(group_id: int) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`delete_group`."""
    from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncGroupRole, AsyncUserGroup
    from rhosocial.user.models.rbac.rebac import AsyncRelationTuple

    group = await AsyncGroup.find_one(group_id)
    if group is None:
        raise LookupError(f"group {group_id} not found")
    if await AsyncGroup.query().where(AsyncGroup.c.parent_id == group_id).all():
        raise ValueError("group has children; delete or move them first")
    backend = AsyncGroup.backend()
    async with backend.transaction():
        members = await (
            AsyncUserGroup.query().where(AsyncUserGroup.c.group_id == group_id).delete_all()
        )
        roles = await (
            AsyncGroupRole.query().where(AsyncGroupRole.c.group_id == group_id).delete_all()
        )
        tuples = await (
            AsyncRelationTuple.query()
            .where(AsyncRelationTuple.c.resource_type == "group")
            .where(AsyncRelationTuple.c.object_id == str(group_id))
            .delete_all()
        )
        await group.delete()
    await _bump_epoch_async()
    return {
        "group_id": group_id,
        "user_groups": members,
        "group_roles": roles,
        "relation_tuples": tuples,
    }


__all__ = [
    "ACTIVE_STATUS",
    "DISABLED_STATUS",
    "list_users",
    "list_users_async",
    "get_user",
    "get_user_async",
    "set_user_status",
    "set_user_status_async",
    "update_user_profile",
    "update_user_profile_async",
    "list_groups",
    "list_groups_async",
    "create_group",
    "create_group_async",
    "add_group_member",
    "add_group_member_async",
    "remove_group_member",
    "remove_group_member_async",
    "list_roles",
    "list_roles_async",
    "list_user_roles",
    "list_user_roles_async",
    "list_user_groups",
    "list_user_groups_async",
    "list_group_members",
    "list_group_members_async",
    "list_group_roles",
    "list_group_roles_async",
    "list_user_identities",
    "list_user_identities_async",
    "assign_role",
    "assign_role_async",
    "revoke_role",
    "revoke_role_async",
    "delete_role",
    "delete_role_async",
    "delete_group",
    "delete_group_async",
    "list_permissions",
    "list_permissions_async",
    "list_permission_audits",
    "list_permission_audits_async",
]
