# src/rhosocial/user/app/local/profile.py
"""Example user profile — optional identity attributes.

``user_infos`` keeps one row per user: a username, an email, a display name
and a status. It is an example, not the core: importing this module registers
the table and exposes the create/lookup helpers. Applications may define their
own model with a ``user_id`` primary key instead.

Uniqueness of ``username`` and ``email`` is enforced by the database. If you
replace the table, keep those constraints: they are what prevents two rows
from claiming the same value.
"""

from datetime import datetime, timezone
from typing import ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.backend.expression import ColumnUniqueConstraint
from rhosocial.activerecord.backend.expression.types import (
    IntegerType,
    TextType,
    VarCharType,
)
from rhosocial.activerecord.base import UseConstraint, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import DefaultTimestampMixin
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from rhosocial.user._sources import register_source
from rhosocial.user.identity.deletion import register_purge_hooks
from rhosocial.user.rbac.policy import (
    register_user_import,
    register_user_label_resolver,
)

DEFAULT_STATUS = "active"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- models ------------------------------------------------------------------


@register_source("local_app")
class UserInfo(DefaultTimestampMixin, ActiveRecord):
    """Preset profile row: 1:1 with :class:`User` through ``user_id``."""

    @classmethod
    def table_name(cls):
        return "user_infos"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    username: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    email: Annotated[
        str,
        UseSqlType(VarCharType(length=255)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None
    status: Annotated[str, UseSqlType(VarCharType(length=16))] = DEFAULT_STATUS

    #: Profile data belongs to exactly one account.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserInfo(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserInfo`."""

    @classmethod
    def table_name(cls):
        return "user_infos"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    username: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    email: Annotated[
        str,
        UseSqlType(VarCharType(length=255)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None
    status: Annotated[str, UseSqlType(VarCharType(length=16))] = DEFAULT_STATUS

    c: ClassVar[FieldProxy] = FieldProxy()


# --- DDL ----------------------------------------------------------------------

# --- helpers (sync + async twins) ---------------------------------------------


def user_info(user, model=UserInfo):
    """Return the profile row of *user*, or ``None``."""
    rows = model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


def _find_user(info_model, field, value):
    from rhosocial.user.identity.models import User

    rows = info_model.query().where(field == value).all()
    if not rows:
        return None
    return User.find_one(rows[0].user_id)


def find_by_username(username: str, model=UserInfo) -> Optional[object]:
    """Resolve the user whose *username* is *username* (global namespace)."""
    return _find_user(model, model.c.username, username)


def find_by_email(email: str, model=UserInfo) -> Optional[object]:
    """Resolve the user whose *email* is *email* (global namespace)."""
    return _find_user(model, model.c.email, email)


def create_user(
    username: str,
    email: str,
    display_name: Optional[str] = None,
    status: str = DEFAULT_STATUS,
    model=UserInfo,
):
    """Create the identity row and its profile row in one transaction."""
    from rhosocial.user.identity.models import User

    backend = User.backend()
    if backend is None:
        raise RuntimeError("User has no backend configured")
    with backend.transaction():
        user = User()
        user.save()
        info = model(
            user_id=user.id,
            username=username,
            email=email,
            display_name=display_name,
            status=status,
        )
        info.save()
    return user


def update_identity(
    user,
    *,
    username: Optional[str] = None,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    status: Optional[str] = None,
    model=UserInfo,
):
    """Update profile attributes (uniqueness violations surface from the DB)."""
    info = user_info(user, model)
    if info is None:
        raise ValueError(f"user {user.id} has no profile row")
    if username is not None:
        info.username = username
    if email is not None:
        info.email = email
    if display_name is not None:
        info.display_name = display_name
    if status is not None:
        info.status = status
    info.save()
    return info


def delete_user(user, model=UserInfo) -> int:
    """Delete the profile row first, then the identity row."""
    from rhosocial.user.identity.models import User

    backend = User.backend()
    with backend.transaction():
        info = user_info(user, model)
        if info is not None:
            info.delete()
        user.delete()
    return 1


async def user_info_async(user, model=AsyncUserInfo):
    rows = await model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


async def _find_user_async(info_model, field, value):
    from rhosocial.user.identity.models import AsyncUser

    rows = await info_model.query().where(field == value).all()
    if not rows:
        return None
    return await AsyncUser.find_one(rows[0].user_id)


async def find_by_username_async(username: str, model=AsyncUserInfo):
    return await _find_user_async(model, model.c.username, username)


async def find_by_email_async(email: str, model=AsyncUserInfo):
    return await _find_user_async(model, model.c.email, email)


async def create_user_async(
    username: str,
    email: str,
    display_name: Optional[str] = None,
    status: str = DEFAULT_STATUS,
    model=AsyncUserInfo,
):
    from rhosocial.user.identity.models import AsyncUser

    backend = AsyncUser.backend()
    if backend is None:
        raise RuntimeError("AsyncUser has no backend configured")
    async with backend.transaction():
        user = AsyncUser()
        await user.save()
        info = model(
            user_id=user.id,
            username=username,
            email=email,
            display_name=display_name,
            status=status,
        )
        await info.save()
    return user


async def update_identity_async(
    user,
    *,
    username: Optional[str] = None,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    status: Optional[str] = None,
    model=AsyncUserInfo,
):
    info = await user_info_async(user, model)
    if info is None:
        raise ValueError(f"user {user.id} has no profile row")
    if username is not None:
        info.username = username
    if email is not None:
        info.email = email
    if display_name is not None:
        info.display_name = display_name
    if status is not None:
        info.status = status
    await info.save()
    return info


async def delete_user_async(user, model=AsyncUserInfo) -> int:
    from rhosocial.user.identity.models import AsyncUser

    backend = AsyncUser.backend()
    async with backend.transaction():
        info = await user_info_async(user, model)
        if info is not None:
            await info.delete()
        await user.delete()
    return 1


# --- application registration -------------------------------------------------


def _profile_labels():
    """Policy export labels: local user id -> username."""
    return {row.user_id: row.username for row in UserInfo.query().all()}


def _purge_profile(user) -> int:
    return UserInfo.query().where(UserInfo.c.user_id == user.id).delete_all()


async def _purge_profile_async(user) -> int:
    return await (
        AsyncUserInfo.query().where(AsyncUserInfo.c.user_id == user.id).delete_all()
    )


register_user_label_resolver(_profile_labels)
register_purge_hooks(_purge_profile, _purge_profile_async)


def _resolve_profile_label(label: str):
    from rhosocial.user.identity.models import User

    UserInfo.__backend__ = User.backend()
    row = UserInfo.find_one(UserInfo.c.username == label)
    return row.user_id if row is not None else None


def _create_profile_label(label: str):
    return create_user(label, f"{label}@imported.local").id


register_user_import(_resolve_profile_label, _create_profile_label)
