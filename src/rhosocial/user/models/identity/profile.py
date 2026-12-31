# src/rhosocial/user/models/identity/profile.py
"""The optional profile: the human-readable half of an identity.

:class:`~rhosocial.user.models.identity.models.User` deliberately carries only an id,
timestamps and the session epoch.  A standalone deployment, however, signs
people in by name and needs a place to record that they are disabled, so the
attributes every such deployment needs live in this optional module:

``username``
    The login name.  ``UNIQUE``: two accounts cannot answer to one name.
``email``
    ``UNIQUE`` as well; the same address may not identify two accounts.
``display_name``
    What the interface shows when it is not showing the login name.
``status``
    ``active`` / ``disabled``.  It is the column
    :class:`~rhosocial.user.identity.session.AsyncUserAccountSource` reads,
    so disabling an account stops its sessions and tokens immediately.  The
    declared default reaches the DDL (``DEFAULT 'active'``), so a raw insert
    or a backfill that omits the column lands in the state an ORM write does.
    **Status is a transition, not an attribute write**: every value change
    bumps ``users.session_epoch`` in the same transaction
    (:meth:`ProfileRecord.set_status`), so a disable followed by an enable
    cannot revalidate a cookie issued before the disable.

The table is registered as an ``identity`` DDL source when this module is
imported, exactly like the other optional modules (``password``,
``federation``, ``token``, ...).  That is the whole opt-in: ``rar-user init``
and :func:`rhosocial.user.models.impl.postgres.schema.create_all` create ``user_infos`` for whoever
imported this module, and nobody else's schema grows a table it did not ask for.

It is an *example* as much as a prescription: an application may keep the
attributes in its own 1:1 model instead and pass it to the helpers' ``model=``
parameter, or to ``AsyncUserAccountSource(status_model=...)``.  The key shape
(``user_id`` primary key, not auto-generated, foreign key to ``users.id`` with
``CASCADE``) is what makes that substitution possible.
"""

from __future__ import annotations

import asyncio
from typing import Any, ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import UseConstraint, UseIndex, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import (
    ColumnDefaultConstraint,
    ColumnUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.types import (
    IntegerType,
    TextType,
    VarCharType,
)
from rhosocial.activerecord.field import DefaultTimestampMixin

from ..._sources import register_source
from ...events import emit, emit_async
from .models import AsyncUser, User
from ...identity.session import (
    ACTIVE_STATUS,
    AsyncSessionEpoch,
    DISABLED_STATUS,
    SessionEpoch,
)

#: The table this module registers.
TABLE_NAME = "user_infos"

#: Status of a profile that may sign in and whose credentials are accepted.
DEFAULT_STATUS = ACTIVE_STATUS

#: Bound of the login name.  A username participates in a UNIQUE constraint,
#: so it is a bounded VARCHAR on every backend, never TEXT.
USERNAME_LENGTH = 128

#: Bound of the email address (RFC 5321 puts the whole address below this).
EMAIL_LENGTH = 255

#: Bound of the status column.
STATUS_LENGTH = 16

#: Statuses a profile may carry.
STATUSES = (ACTIVE_STATUS, DISABLED_STATUS)


# --- models ------------------------------------------------------------------


@register_source("identity")
class UserInfo(DefaultTimestampMixin, ActiveRecord):
    """One person's profile: login name, address, display name and status."""

    @classmethod
    def table_name(cls):
        return TABLE_NAME

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    username: Annotated[
        str,
        UseSqlType(VarCharType(length=USERNAME_LENGTH)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["username"],
            name="uq_user_infos_username",
        ),
    ]
    email: Annotated[
        str,
        UseSqlType(VarCharType(length=EMAIL_LENGTH)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["email"],
            name="uq_user_infos_email",
        ),
    ]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None
    status: Annotated[
        str,
        UseSqlType(VarCharType(length=STATUS_LENGTH)),
        UseConstraint(ColumnDefaultConstraint, value=DEFAULT_STATUS),
        UseIndex(name="idx_user_infos_status", columns=["status"], if_not_exists=True),
    ] = DEFAULT_STATUS

    #: Profile data belongs to exactly one account and leaves with it.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserInfo(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserInfo`."""

    @classmethod
    def table_name(cls):
        return TABLE_NAME

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    username: Annotated[
        str,
        UseSqlType(VarCharType(length=USERNAME_LENGTH)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["username"],
            name="uq_user_infos_username",
        ),
    ]
    email: Annotated[
        str,
        UseSqlType(VarCharType(length=EMAIL_LENGTH)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["email"],
            name="uq_user_infos_email",
        ),
    ]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None
    status: Annotated[
        str,
        UseSqlType(VarCharType(length=STATUS_LENGTH)),
        UseConstraint(ColumnDefaultConstraint, value=DEFAULT_STATUS),
        UseIndex(name="idx_user_infos_status", columns=["status"], if_not_exists=True),
    ] = DEFAULT_STATUS

    c: ClassVar[FieldProxy] = FieldProxy()


# --- helpers (sync + async twins) --------------------------------------------


class ProfileRecord:
    """Look a profile row up, or create one beside its identity row.

    One implementation for both rails: the async twin calls the same queries
    through the ``Async*`` models.  ``model`` defaults to the shipped table and
    may name an application's own 1:1 model instead.
    """

    @staticmethod
    def of(user: Any, model: Any = UserInfo) -> Optional[Any]:
        """Return the profile row of *user*, or ``None``."""
        rows = model.query().where(model.c.user_id == user.id).all()
        return rows[0] if rows else None

    @staticmethod
    def find_by(model: Any, field: Any, value: Any) -> Optional[Any]:
        """The user whose profile *field* equals *value* (global namespace)."""
        rows = model.query().where(field == value).all()
        if not rows:
            return None
        return User.find_one(rows[0].user_id)

    @classmethod
    def by_username(cls, username: str, model: Any = UserInfo) -> Optional[Any]:
        return cls.find_by(model, model.c.username, username)

    @classmethod
    def by_email(cls, email: str, model: Any = UserInfo) -> Optional[Any]:
        return cls.find_by(model, model.c.email, email)

    @staticmethod
    def create(
        username: str,
        email: str,
        display_name: Optional[str] = None,
        status: str = DEFAULT_STATUS,
        model: Any = UserInfo,
    ) -> Any:
        """Insert the identity row and its profile row in one transaction."""
        backend = User.backend()
        if backend is None:
            raise RuntimeError("User has no backend configured")
        with backend.transaction():
            user = User()
            user.save()
            profile = model(
                user_id=user.id,
                username=username,
                email=email,
                display_name=display_name,
                status=status,
            )
            profile.save()
        return user

    @staticmethod
    def set_status(user: Any, status: str, model: Any = UserInfo) -> Any:
        """Move the profile to *status*, revoking sessions issued before it.

        A status is not an attribute: it decides whether the account's
        cookies and tokens are accepted at all.  Every *transition* therefore
        moves ``users.session_epoch`` in the same transaction as the profile
        write, so no cookie issued under the previous status survives it.

        That covers every direction, not just ``active -> disabled``: a
        disable followed by an enable must not revalidate the cookies that
        were handed out before the disable, and a status an application adds
        later gets the same treatment without touching this module.  The rule
        is "the value changed", not a list of known values.

        A write that does not change the value bumps nothing, so a redundant
        update does not sign the account's users out.
        """
        backend = User.backend()
        if backend is None:
            raise RuntimeError("User has no backend configured")
        with backend.transaction():
            profile = ProfileRecord.of(user, model)
            if profile is None:
                raise ValueError(f"user {user.id} has no profile row")
            if str(profile.status) == status:
                return profile
            profile.status = status
            profile.save()
            SessionEpoch.bump(user)
        return profile

    @staticmethod
    def update(
        user: Any,
        *,
        username: Optional[str] = None,
        email: Optional[str] = None,
        display_name: Optional[str] = None,
        status: Optional[str] = None,
        model: Any = UserInfo,
    ) -> Any:
        """Update profile attributes; a ``None`` argument leaves one unchanged.

        ``status`` is not written here: it is a transition and goes through
        :meth:`set_status` in this same transaction, so the epoch rule holds
        for every status write.  The other attributes never move the epoch:
        a display-name change must not sign anyone out.
        """
        backend = User.backend()
        if backend is None:
            raise RuntimeError("User has no backend configured")
        with backend.transaction():
            profile = ProfileRecord.of(user, model)
            if profile is None:
                raise ValueError(f"user {user.id} has no profile row")
            if status is not None:
                profile = ProfileRecord.set_status(user, status, model=model)
            changed = False
            if username is not None:
                profile.username = username
                changed = True
            if email is not None:
                profile.email = email
                changed = True
            if display_name is not None:
                profile.display_name = display_name
                changed = True
            if changed:
                profile.save()
        return profile

    @staticmethod
    def delete(user: Any, model: Any = UserInfo) -> int:
        """Delete the profile row first, then the identity row."""
        backend = User.backend()
        with backend.transaction():
            profile = ProfileRecord.of(user, model)
            if profile is not None:
                profile.delete()
            user.delete()
        return 1


class AsyncProfileRecord:
    """Async twin of :class:`ProfileRecord`."""

    @staticmethod
    async def of(user: Any, model: Any = AsyncUserInfo) -> Optional[Any]:
        rows = await model.query().where(model.c.user_id == user.id).all()
        return rows[0] if rows else None

    @staticmethod
    async def find_by(model: Any, field: Any, value: Any) -> Optional[Any]:
        rows = await model.query().where(field == value).all()
        if not rows:
            return None
        return await AsyncUser.find_one(rows[0].user_id)

    @classmethod
    async def by_username(cls, username: str, model: Any = AsyncUserInfo) -> Optional[Any]:
        return await cls.find_by(model, model.c.username, username)

    @classmethod
    async def by_email(cls, email: str, model: Any = AsyncUserInfo) -> Optional[Any]:
        return await cls.find_by(model, model.c.email, email)

    @staticmethod
    async def create(
        username: str,
        email: str,
        display_name: Optional[str] = None,
        status: str = DEFAULT_STATUS,
        model: Any = AsyncUserInfo,
    ) -> Any:
        backend = AsyncUser.backend()
        if backend is None:
            raise RuntimeError("AsyncUser has no backend configured")
        async with backend.transaction():
            user = AsyncUser()
            await user.save()
            profile = model(
                user_id=user.id,
                username=username,
                email=email,
                display_name=display_name,
                status=status,
            )
            await profile.save()
        return user

    @staticmethod
    async def set_status(user: Any, status: str, model: Any = AsyncUserInfo) -> Any:
        """Async twin of :meth:`ProfileRecord.set_status`."""
        backend = AsyncUser.backend()
        if backend is None:
            raise RuntimeError("AsyncUser has no backend configured")
        async with backend.transaction():
            profile = await AsyncProfileRecord.of(user, model)
            if profile is None:
                raise ValueError(f"user {user.id} has no profile row")
            if str(profile.status) == status:
                return profile
            profile.status = status
            await profile.save()
            await AsyncSessionEpoch.bump(user)
        return profile

    @staticmethod
    async def update(
        user: Any,
        *,
        username: Optional[str] = None,
        email: Optional[str] = None,
        display_name: Optional[str] = None,
        status: Optional[str] = None,
        model: Any = AsyncUserInfo,
    ) -> Any:
        """Async twin of :meth:`ProfileRecord.update`."""
        backend = AsyncUser.backend()
        if backend is None:
            raise RuntimeError("AsyncUser has no backend configured")
        async with backend.transaction():
            profile = await AsyncProfileRecord.of(user, model)
            if profile is None:
                raise ValueError(f"user {user.id} has no profile row")
            if status is not None:
                profile = await AsyncProfileRecord.set_status(user, status, model=model)
            changed = False
            if username is not None:
                profile.username = username
                changed = True
            if email is not None:
                profile.email = email
                changed = True
            if display_name is not None:
                profile.display_name = display_name
                changed = True
            if changed:
                await profile.save()
        return profile

    @staticmethod
    async def delete(user: Any, model: Any = AsyncUserInfo) -> int:
        backend = AsyncUser.backend()
        async with backend.transaction():
            profile = await AsyncProfileRecord.of(user, model)
            if profile is not None:
                await profile.delete()
            await user.delete()
        return 1


class AccountRecord:
    """Create a whole account — identity, profile and credentials — atomically.

    A login needs three rows to agree: the ``users`` anchor, the ``user_infos``
    profile a standalone sign-in reads, and the ``password_auths`` credential.
    Creating them through separate helpers leaves a window in which a failure
    (a duplicate username, a hashing error, a dropped connection) persists the
    anchor and the profile with nothing to sign in with — an account that
    exists but cannot be used, and whose name is now taken.

    So they share one transaction: either all three rows commit or none does.
    That is what this class is for, on both rails; :class:`ProfileRecord` /
    :class:`AsyncProfileRecord` stay the helpers for an account *without*
    credentials, and :func:`rhosocial.user.models.identity.password.set_password`
    stays the helper for rotating a credential afterwards.

    ``password=None`` (the default) creates no credential.  A fresh account has
    issued nothing, so its ``session_epoch`` stays where ``users`` puts it
    (``0``); a rotation — not a creation — is what moves the epoch.

    ``model`` / ``credential_model`` name the rows, so an application that
    keeps its own profile or credential model passes it instead of the shipped
    one.  The credential class is imported on first use, which is also the
    adopt-by-import step for the ``password_auths`` table: an account created
    without a password never registers it.
    """

    @staticmethod
    def credential_model(credential_model: Any, *, is_async: bool) -> Any:
        """The credential row class for this rail (imported when not named)."""
        if credential_model is not None:
            return credential_model
        from .password import AsyncPasswordAuth, PasswordAuth

        return AsyncPasswordAuth if is_async else PasswordAuth

    @classmethod
    def create(
        cls,
        username: str,
        email: str,
        password: Optional[str] = None,
        display_name: Optional[str] = None,
        status: str = DEFAULT_STATUS,
        model: Any = UserInfo,
        credential_model: Any = None,
    ) -> Any:
        """Insert the account's rows in one transaction; return the anchor."""
        backend = User.backend()
        if backend is None:
            raise RuntimeError("User has no backend configured")
        credential = None
        secret_hash = None
        if password is not None:
            from .password import hash_secret

            credential = cls.credential_model(credential_model, is_async=False)
            secret_hash = hash_secret(password)
        with backend.transaction():
            user = User()
            user.save()
            profile = model(
                user_id=user.id,
                username=username,
                email=email,
                display_name=display_name,
                status=status,
            )
            profile.save()
            if credential is not None:
                row = credential(user_id=user.id, secret_hash=secret_hash)
                row.save()
        if credential is not None:
            emit(
                "credential.created",
                entity_type="credential",
                entity_id=row.id,
                actor_user_id=user.id,
                after={"user_id": user.id, "is_active": True},
            )
        return user

    @classmethod
    async def create_async(
        cls,
        username: str,
        email: str,
        password: Optional[str] = None,
        display_name: Optional[str] = None,
        status: str = DEFAULT_STATUS,
        model: Any = AsyncUserInfo,
        credential_model: Any = None,
    ) -> Any:
        """Async twin of :meth:`create`."""
        backend = AsyncUser.backend()
        if backend is None:
            raise RuntimeError("AsyncUser has no backend configured")
        credential = None
        secret_hash = None
        if password is not None:
            from .password import hash_secret

            credential = cls.credential_model(credential_model, is_async=True)
            secret_hash = await asyncio.to_thread(hash_secret, password)
        async with backend.transaction():
            user = AsyncUser()
            await user.save()
            profile = model(
                user_id=user.id,
                username=username,
                email=email,
                display_name=display_name,
                status=status,
            )
            await profile.save()
            if credential is not None:
                row = credential(user_id=user.id, secret_hash=secret_hash)
                await row.save()
        if credential is not None:
            await emit_async(
                "credential.created",
                entity_type="credential",
                entity_id=row.id,
                actor_user_id=user.id,
                after={"user_id": user.id, "is_active": True},
            )
        return user


# The application-facing helper names; each forwards to the value object so
# there is one implementation of each operation rather than two conventions.


def user_info(user: Any, model: Any = UserInfo) -> Optional[Any]:
    """Return the profile row of *user*, or ``None``."""
    return ProfileRecord.of(user, model)


def find_by_username(username: str, model: Any = UserInfo) -> Optional[Any]:
    """Resolve the user whose *username* is *username* (global namespace)."""
    return ProfileRecord.by_username(username, model)


def find_by_email(email: str, model: Any = UserInfo) -> Optional[Any]:
    """Resolve the user whose *email* is *email* (global namespace)."""
    return ProfileRecord.by_email(email, model)


def create_user(
    username: str,
    email: str,
    display_name: Optional[str] = None,
    status: str = DEFAULT_STATUS,
    model: Any = UserInfo,
) -> Any:
    """Create the identity row and its profile row in one transaction."""
    return ProfileRecord.create(username, email, display_name, status, model)


def create_account(
    username: str,
    email: str,
    password: Optional[str] = None,
    display_name: Optional[str] = None,
    status: str = DEFAULT_STATUS,
    model: Any = UserInfo,
    credential_model: Any = None,
) -> Any:
    """Create identity, profile and (optionally) credentials in one transaction.

    The single entry point for provisioning a signable-in account: a failure
    anywhere in the sequence leaves no row behind.  ``password=None`` creates
    no ``password_auths`` row, so the account exists but has no credential.
    """
    return AccountRecord.create(
        username,
        email,
        password,
        display_name,
        status,
        model,
        credential_model,
    )


def update_identity(
    user: Any,
    *,
    username: Optional[str] = None,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    status: Optional[str] = None,
    model: Any = UserInfo,
) -> Any:
    """Update profile attributes (uniqueness violations surface from the DB).

    A ``status`` argument is a transition and bumps the session epoch.
    """
    return ProfileRecord.update(
        user,
        username=username,
        email=email,
        display_name=display_name,
        status=status,
        model=model,
    )


def set_profile_status(user: Any, status: str, model: Any = UserInfo) -> Any:
    """Move the profile to *status* and revoke every session issued before it.

    The single path for ``active <-> disabled`` and any status an
    application adds: the profile write and the ``users.session_epoch`` bump
    share one transaction, and an unchanged value bumps nothing.
    """
    return ProfileRecord.set_status(user, status, model)


def delete_user(user: Any, model: Any = UserInfo) -> int:
    """Delete the profile row first, then the identity row."""
    return ProfileRecord.delete(user, model)


async def user_info_async(user: Any, model: Any = AsyncUserInfo) -> Optional[Any]:
    """Asynchronous counterpart of :func:`user_info`."""
    return await AsyncProfileRecord.of(user, model)


async def find_by_username_async(username: str, model: Any = AsyncUserInfo) -> Optional[Any]:
    """Asynchronous counterpart of :func:`find_by_username`."""
    return await AsyncProfileRecord.by_username(username, model)


async def find_by_email_async(email: str, model: Any = AsyncUserInfo) -> Optional[Any]:
    """Asynchronous counterpart of :func:`find_by_email`."""
    return await AsyncProfileRecord.by_email(email, model)


async def create_user_async(
    username: str,
    email: str,
    display_name: Optional[str] = None,
    status: str = DEFAULT_STATUS,
    model: Any = AsyncUserInfo,
) -> Any:
    """Asynchronous counterpart of :func:`create_user`."""
    return await AsyncProfileRecord.create(username, email, display_name, status, model)


async def create_account_async(
    username: str,
    email: str,
    password: Optional[str] = None,
    display_name: Optional[str] = None,
    status: str = DEFAULT_STATUS,
    model: Any = AsyncUserInfo,
    credential_model: Any = None,
) -> Any:
    """Asynchronous counterpart of :func:`create_account`."""
    return await AccountRecord.create_async(
        username,
        email,
        password,
        display_name,
        status,
        model,
        credential_model,
    )


async def update_identity_async(
    user: Any,
    *,
    username: Optional[str] = None,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    status: Optional[str] = None,
    model: Any = AsyncUserInfo,
) -> Any:
    """Asynchronous counterpart of :func:`update_identity`."""
    return await AsyncProfileRecord.update(
        user,
        username=username,
        email=email,
        display_name=display_name,
        status=status,
        model=model,
    )


async def set_profile_status_async(
    user: Any, status: str, model: Any = AsyncUserInfo
) -> Any:
    """Asynchronous counterpart of :func:`set_profile_status`."""
    return await AsyncProfileRecord.set_status(user, status, model)


async def delete_user_async(user: Any, model: Any = AsyncUserInfo) -> int:
    """Asynchronous counterpart of :func:`delete_user`."""
    return await AsyncProfileRecord.delete(user, model)


__all__ = [
    "AccountRecord",
    "AsyncProfileRecord",
    "AsyncUserInfo",
    "DEFAULT_STATUS",
    "EMAIL_LENGTH",
    "ProfileRecord",
    "STATUSES",
    "STATUS_LENGTH",
    "TABLE_NAME",
    "USERNAME_LENGTH",
    "UserInfo",
    "create_account",
    "create_account_async",
    "create_user",
    "create_user_async",
    "delete_user",
    "delete_user_async",
    "find_by_email",
    "find_by_email_async",
    "find_by_username",
    "find_by_username_async",
    "set_profile_status",
    "set_profile_status_async",
    "update_identity",
    "update_identity_async",
    "user_info",
    "user_info_async",
]
