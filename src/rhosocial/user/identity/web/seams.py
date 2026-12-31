# src/rhosocial/user/identity/web/seams.py
"""The three database seams the login surface calls.

The surface owns no SQL.  It knows *that* a username resolves to an account,
*that* a password can be checked and *that* an account's present state can be
read; which tables answer those questions is the application's decision.  That
is what lets the same router mount into the shipped application (profile rows in
``user_infos``) and into a service that keeps its own directory table.

:class:`LocalPasswordCheck` is the shipped implementation for deployments that
adopted :mod:`rhosocial.user.models.identity.password`.  It also verifies an unknown
username against a fixed hash, so a failed lookup costs the same wall time as a
wrong password and the username space is not enumerable by timing.
"""

from __future__ import annotations

from typing import Any, Optional, Protocol, runtime_checkable


@runtime_checkable
class UsernameLookup(Protocol):
    """Resolve a typed username to the account it names."""

    async def find_user(self, username: str) -> Optional[Any]:
        """The account row, or ``None`` when no account has that username."""
        ...


@runtime_checkable
class PasswordCheck(Protocol):
    """Check a password, and spend the same time when there is no account."""

    async def check(self, user: Any, password: str) -> bool:
        """Whether *password* is the active credential of *user*."""
        ...

    async def refuse(self, password: str) -> None:
        """Spend one verification's worth of time on a failed lookup."""
        ...


#: A scrypt hash of a value that is nobody's password.  Verification against it
#: makes an unknown username cost what a wrong password costs.
UNKNOWN_USER_HASH = (
    "scrypt$16384$8$1$vTey5T2EeB4UYT8SKPbvrA=="
    "$L7oVHUDzPvtK+ISrDSXVp/KLQ//n2cby76i75+GERqc="
)


class LocalPasswordCheck:
    """Password verification against ``password_auths``.

    The credential module is imported here rather than at module scope so the
    surface's other pieces (the value objects, the catalogue) stay importable
    in a process that has not adopted password credentials yet.
    """

    UNKNOWN_USER_HASH = UNKNOWN_USER_HASH

    async def check(self, user: Any, password: str) -> bool:
        from ...models.identity.password import check_password_async

        return bool(await check_password_async(user, password))

    async def refuse(self, password: str) -> None:
        from ...models.identity.password import verify_secret

        verify_secret(password, UNKNOWN_USER_HASH)


class LocalProfileUsernameLookup:
    """The default username seam: ``user_infos.username`` -> ``users`` row.

    A deployment that imported the optional profile module
    (:mod:`rhosocial.user.models.identity.profile`) needs to supply nothing: the login
    name is the profile's ``username`` column, and the account is the ``users``
    row its ``user_id`` points at.  The module is imported lazily here so a
    process that never adopted it pays nothing and the surface stays importable
    without the table.
    """

    async def find_user(self, username: str) -> Optional[Any]:
        """The account whose profile carries *username*, or ``None``."""
        name = (username or "").strip()
        if not name:
            return None
        from ...models.identity.models import AsyncUser
        from ...models.identity.profile import AsyncUserInfo

        rows = (
            await AsyncUserInfo.query()
            .where(AsyncUserInfo.c.username == name)
            .all()
        )
        if not rows:
            return None
        return await AsyncUser.find_one(rows[0].user_id)


__all__ = [
    "LocalPasswordCheck",
    "LocalProfileUsernameLookup",
    "PasswordCheck",
    "UNKNOWN_USER_HASH",
    "UsernameLookup",
]
