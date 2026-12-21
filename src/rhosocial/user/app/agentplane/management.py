# src/rhosocial/user/app/agentplane/management.py
"""Management operations for the agentplane application.

All protocol-free operations come from :mod:`rhosocial.user.app.local.management`.
The two status-changing entry points are wrapped here so disabling or
enabling an account also updates the Keycloak account and the tracker
directory projection, exactly as the platform deployment requires.
"""

import logging
from typing import Any, Dict, Optional

from rhosocial.user.app.local.management import (
    ACTIVE_STATUS,
    DISABLED_STATUS,
    _bump_epoch,
    _bump_epoch_async,
    _ensure_not_last_super_admin,
    _ensure_not_last_super_admin_async,
    add_group_member,
    add_group_member_async,
    assign_role,
    assign_role_async,
    create_group,
    create_group_async,
    delete_group,
    delete_group_async,
    delete_role,
    delete_role_async,
    get_user,
    get_user_async,
    list_group_members,
    list_group_members_async,
    list_group_roles,
    list_group_roles_async,
    list_groups,
    list_groups_async,
    list_permission_audits,
    list_permission_audits_async,
    list_permissions,
    list_permissions_async,
    list_roles,
    list_roles_async,
    list_user_groups,
    list_user_groups_async,
    list_user_identities,
    list_user_identities_async,
    list_user_roles,
    list_user_roles_async,
    list_users,
    list_users_async,
    remove_group_member,
    remove_group_member_async,
    revoke_role,
    revoke_role_async,
)

logger = logging.getLogger(__name__)


def _sync_keycloak_status(user_id: int, status: str) -> None:
    from .keycloak_admin import apply_enabled_sync

    apply_enabled_sync(user_id, status == ACTIVE_STATUS)


async def _sync_keycloak_status_async(user_id: int, status: str) -> None:
    from .keycloak_admin import apply_enabled_async

    await apply_enabled_async(user_id, status == ACTIVE_STATUS)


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


def set_user_status(user_id: int, status: str) -> Dict[str, Any]:
    """Set a user's status, syncing Keycloak first and the tracker after."""
    from rhosocial.user.app.local.profile import update_identity
    from rhosocial.user.identity.models import User

    if status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = User.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status == DISABLED_STATUS:
        _ensure_not_last_super_admin(user_id)
    _sync_keycloak_status(user_id, status)
    update_identity(user, status=status)
    _sync_tracker_status(user_id, status)
    _bump_epoch()
    return get_user(user_id)  # type: ignore[return-value]


async def set_user_status_async(user_id: int, status: str) -> Dict[str, Any]:
    """Asynchronous counterpart of :func:`set_user_status`."""
    from rhosocial.user.app.local.profile import update_identity_async
    from rhosocial.user.identity.models import AsyncUser

    if status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = await AsyncUser.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status == DISABLED_STATUS:
        await _ensure_not_last_super_admin_async(user_id)
    await _sync_keycloak_status_async(user_id, status)
    await update_identity_async(user, status=status)
    await _sync_tracker_status_async(user_id, status)
    await _bump_epoch_async()
    return await get_user_async(user_id)  # type: ignore[return-value]


def update_user_profile(
    user_id: int,
    *,
    username: Optional[str] = None,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    """Update profile fields, syncing Keycloak when the status changes."""
    from rhosocial.user.app.local.profile import update_identity
    from rhosocial.user.identity.models import User

    if status is not None and status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = User.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status == DISABLED_STATUS:
        _ensure_not_last_super_admin(user_id)
    if status is not None:
        _sync_keycloak_status(user_id, status)
    update_identity(
        user,
        username=username,
        email=email,
        display_name=display_name,
        status=status,
    )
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
    from rhosocial.user.app.local.profile import update_identity_async
    from rhosocial.user.identity.models import AsyncUser

    if status is not None and status not in (ACTIVE_STATUS, DISABLED_STATUS):
        raise ValueError(f"unknown status {status!r}")
    user = await AsyncUser.find_one(user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    if status == DISABLED_STATUS:
        await _ensure_not_last_super_admin_async(user_id)
    if status is not None:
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
