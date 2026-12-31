# apps/user_app/src/rhosocial/user_app/models.py
"""The application's derived user model.

``rhosocial.user.models.identity.models.User`` is the relation-free anchor. When an
application wants navigation, it derives the identity model and mixes in the
relations it owns. This module is the reference for that pattern:

- ``AppUser.info``        -> :class:`rhosocial.user_app.profile.UserInfo`
- ``AppUser.preferences`` -> :class:`rhosocial.user_app.preferences.UserPreferences`

Both tables key on ``user_id`` and are created by the application's migration
group, not by the framework.
"""

from typing import ClassVar

from rhosocial.activerecord.relation import AsyncHasOne, HasOne
from rhosocial.user.models.identity.models import AsyncUser, User

from .preferences import AsyncUserPreferences, UserPreferences
from .profile import AsyncUserInfo, UserInfo


class AppUser(User):
    """Identity anchor with the application's 1:1 relations."""

    info: ClassVar[HasOne[UserInfo]] = HasOne(foreign_key="user_id")
    preferences: ClassVar[HasOne[UserPreferences]] = HasOne(foreign_key="user_id")


class AsyncAppUser(AsyncUser):
    """Async twin of :class:`AppUser`."""

    info: ClassVar[AsyncHasOne[AsyncUserInfo]] = AsyncHasOne(foreign_key="user_id")
    preferences: ClassVar[AsyncHasOne[AsyncUserPreferences]] = AsyncHasOne(
        foreign_key="user_id"
    )


__all__ = ["AppUser", "AsyncAppUser"]
