# src/rhosocial/user/links.py
"""Opt-in cross-module relation links.

Base entities ship relation-free so every domain stands alone. When an
application wants navigation sugar — ``user.info()``, ``user.user_roles()``,
``user.user_groups()`` — it composes a *linked subclass* produced here. Each
factory injects both the descriptor and its annotation into the created class
namespace, which the core metaclass requires for forward-reference resolution.

Nothing in the framework imports this module: links are purely consumer-side.
The ``groups`` variant requires ``rhosocial.user.rbac.groups`` to be imported.
"""

from typing import ClassVar

from rhosocial.activerecord.model import AsyncActiveRecord
from rhosocial.activerecord.relation import (
    HasOne,
    HasMany,
    AsyncHasOne,
    AsyncHasMany,
)

from .identity.models import User
from .identity.profile import UserInfo, AsyncUserInfo
from .rbac.models import UserRole, AsyncUserRole

_CACHE = {}


def _cached(key: str, build):
    if key not in _CACHE:
        _CACHE[key] = build()
    return _CACHE[key]


def _is_async(base) -> bool:
    return issubclass(base, AsyncActiveRecord)


def user_with_profile(base=User):
    """``linked.info() -> UserInfo`` (1:1 example profile)."""

    def build():
        if _is_async(base):
            ns = {
                "__annotations__": {
                    "info": ClassVar[AsyncHasOne[AsyncUserInfo]]},
                "info": AsyncHasOne(foreign_key="user_id"),
            }
        else:
            ns = {
                "__annotations__": {"info": ClassVar[HasOne[UserInfo]]},
                "info": HasOne(foreign_key="user_id"),
            }
        return type("Linked" + base.__name__, (base,), ns)

    return _cached(f"u_profile:{base.__qualname__}", build)


def user_with_roles(base=User):
    """``linked.user_roles()`` collection (core RBAC)."""

    def build():
        if _is_async(base):
            ns = {
                "__annotations__": {
                    "user_roles": ClassVar[AsyncHasMany[AsyncUserRole]]},
                "user_roles": AsyncHasMany(foreign_key="user_id"),
            }
        else:
            ns = {
                "__annotations__": {
                    "user_roles": ClassVar[HasMany[UserRole]]},
                "user_roles": HasMany(foreign_key="user_id"),
            }
        return type("Linked" + base.__name__, (base,), ns)

    return _cached(f"u_roles:{base.__qualname__}", build)


def user_with_groups(base=User):
    """``linked.user_groups()`` collection (requires ``rbac.groups``)."""

    def build():
        from .rbac.groups import UserGroup, AsyncUserGroup

        if _is_async(base):
            ns = {
                "__annotations__": {
                    "user_groups": ClassVar[AsyncHasMany[AsyncUserGroup]]},
                "user_groups": AsyncHasMany(foreign_key="user_id"),
            }
        else:
            ns = {
                "__annotations__": {
                    "user_groups": ClassVar[HasMany[UserGroup]]},
                "user_groups": HasMany(foreign_key="user_id"),
            }
        return type("Linked" + base.__name__, (base,), ns)

    return _cached(f"u_groups:{base.__qualname__}", build)


__all__ = [
    "user_with_profile",
    "user_with_roles",
    "user_with_groups",
]
