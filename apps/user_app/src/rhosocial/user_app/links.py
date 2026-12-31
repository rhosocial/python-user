# apps/user_app/src/rhosocial/user_app/links.py
"""Application-side relation links.

The framework's identity anchor has no relation descriptors. This example
composes ``user.info()`` with the application's profile table; applications may
copy or replace it with their own derived model.
"""

from typing import ClassVar

from rhosocial.activerecord.model import AsyncActiveRecord
from rhosocial.activerecord.relation import AsyncHasOne, HasOne
from rhosocial.user.models.identity.models import User

from .profile import AsyncUserInfo, UserInfo

_CACHE = {}


def _cached(key: str, build):
    if key not in _CACHE:
        _CACHE[key] = build()
    return _CACHE[key]


def user_with_profile(base=User):
    """``linked.info() -> UserInfo`` (1:1 application profile)."""

    def build():
        if issubclass(base, AsyncActiveRecord):
            namespace = {
                "__annotations__": {"info": ClassVar[AsyncHasOne[AsyncUserInfo]]},
                "info": AsyncHasOne(foreign_key="user_id"),
            }
        else:
            namespace = {
                "__annotations__": {"info": ClassVar[HasOne[UserInfo]]},
                "info": HasOne(foreign_key="user_id"),
            }
        return type("Linked" + base.__name__, (base,), namespace)

    return _cached(f"u_profile:{base.__qualname__}", build)


__all__ = ["user_with_profile"]
