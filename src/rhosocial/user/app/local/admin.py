# src/rhosocial/user/app/local/admin.py
"""Bootstrap the first local administrator.

The first ``identity_admin`` is never created by a default password or an
implicit login path. An operator runs the CLI init flow (or calls these
helpers after the schema exists) with an explicit username, e-mail and
password. The guard refuses to create a second ``identity_admin`` through this
bootstrap path, so it cannot be abused to mint administrators later.
"""

from __future__ import annotations

from typing import Optional

from rhosocial.user.identity.password import set_password, set_password_async
from rhosocial.user.rbac.models import AsyncRole, AsyncUserRole, Role, UserRole

from .auth import DEFAULT_PASSWORD_MIN_LENGTH, PasswordPolicyError, _check_new_password
from .profile import create_user, create_user_async

ADMIN_ROLE_NAME = "identity_admin"


def _validate_password(password: str, minimum_length: int) -> None:
    _check_new_password(password, minimum_length)


def _has_admin_assignment() -> bool:
    roles = Role.query().where(Role.c.name == ADMIN_ROLE_NAME).all()
    if not roles:
        return False
    role = roles[0]
    return bool(UserRole.query().where(UserRole.c.role_id == role.id).all())


async def _has_admin_assignment_async() -> bool:
    roles = await AsyncRole.query().where(AsyncRole.c.name == ADMIN_ROLE_NAME).all()
    if not roles:
        return False
    role = roles[0]
    return bool(
        await AsyncUserRole.query().where(AsyncUserRole.c.role_id == role.id).all()
    )


def _ensure_admin_role():
    roles = Role.query().where(Role.c.name == ADMIN_ROLE_NAME).all()
    if roles:
        return roles[0]
    role = Role(name=ADMIN_ROLE_NAME, description="identity domain administrator")
    role.save()
    return role


async def _ensure_admin_role_async():
    roles = await AsyncRole.query().where(AsyncRole.c.name == ADMIN_ROLE_NAME).all()
    if roles:
        return roles[0]
    role = AsyncRole(name=ADMIN_ROLE_NAME, description="identity domain administrator")
    await role.save()
    return role


def create_identity_admin(
    username: str,
    email: str,
    password: str,
    *,
    display_name: Optional[str] = None,
    minimum_length: int = DEFAULT_PASSWORD_MIN_LENGTH,
):
    """Create the first user, store its password and grant identity_admin."""
    _validate_password(password, minimum_length)
    if _has_admin_assignment():
        raise ValueError("an identity_admin already exists")
    user = create_user(username, email, display_name=display_name)
    set_password(user, password)
    role = _ensure_admin_role()
    UserRole(user_id=user.id, role_id=role.id).save()
    return user


async def create_identity_admin_async(
    username: str,
    email: str,
    password: str,
    *,
    display_name: Optional[str] = None,
    minimum_length: int = DEFAULT_PASSWORD_MIN_LENGTH,
):
    """Async twin of :func:`create_identity_admin`."""
    _validate_password(password, minimum_length)
    if await _has_admin_assignment_async():
        raise ValueError("an identity_admin already exists")
    user = await create_user_async(username, email, display_name=display_name)
    await set_password_async(user, password)
    role = await _ensure_admin_role_async()
    await AsyncUserRole(user_id=user.id, role_id=role.id).save()
    return user


__all__ = [
    "ADMIN_ROLE_NAME",
    "PasswordPolicyError",
    "create_identity_admin",
    "create_identity_admin_async",
]
