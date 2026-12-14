# src/rhosocial/user/identity/__init__.py
"""Identity domain.

Importing this package registers the ``users`` table: one row per user, with
an id and timestamps. Optional modules register their tables only when
imported:

- :mod:`rhosocial.user.identity.profile` — the example ``user_infos`` profile
  (username, email, display name, status) and the create/lookup helpers;
- :mod:`rhosocial.user.identity.password` — ``password_auths``;
- :mod:`rhosocial.user.identity.federation` — ``external_identities``;
- :mod:`rhosocial.user.identity.deletion` — ``deletion_requests`` and
  ``identity_tombstones`` (the erasure workflow; a tombstone refuses a later
  re-link of a deleted external identity).

Names from ``profile`` are available here lazily, so
``from rhosocial.user.identity import UserInfo`` also registers the example
table.
"""

from .models import User, AsyncUser  # registers users + its field declarations

__all__ = ["User", "AsyncUser"]

_PROFILE_NAMES = {
    "UserInfo", "AsyncUserInfo",
    "user_info", "find_by_username", "find_by_email",
    "create_user", "update_identity", "delete_user",
    "user_info_async", "find_by_username_async", "find_by_email_async",
    "create_user_async", "update_identity_async", "delete_user_async",
}


def __getattr__(name):
    if name in _PROFILE_NAMES:
        from . import profile
        return getattr(profile, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
