# src/rhosocial/user/app/local/contacts.py
"""Application-owned contact, sensitive and social-account data.

China-specific identifiers and international social handles are deliberately
kept out of the identity anchor and out of the login credential store:

- ``app_user_contacts``  -- phone as a verified login identifier;
- ``app_user_sensitive`` -- national ID and address, isolated for access and
  retention control;
- ``app_user_social_accounts`` -- WeChat / Google / Facebook / Microsoft /
  GitHub handles, currently *registered only*, never used for sign-in.

Only :mod:`rhosocial.user.identity.federation` owns authentication links.
A registered social handle is not a login credential and must not be treated
as one until a verified binding flow exists.
"""

import re
from typing import Annotated, ClassVar, Optional

from rhosocial.activerecord.backend.expression import (
    ColumnDefaultConstraint,
    ColumnUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.types import (
    BooleanType,
    IntegerType,
    TextType,
    VarCharType,
)
from rhosocial.activerecord.base import UseConstraint, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import DefaultTimestampMixin, IntegerPKMixin
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from rhosocial.user._sources import register_source
from rhosocial.user.identity.deletion import register_purge_hooks

SOCIAL_PROVIDERS: tuple[str, ...] = (
    "wechat",
    "google",
    "facebook",
    "microsoft",
    "github",
)
SOCIAL_STATE_REGISTERED = "registered"

_PHONE = re.compile(r"^\+?[0-9][0-9 ()-]{5,31}$")


def normalize_phone(value: str) -> str:
    """Strip separators and validate a phone number shape."""
    phone = re.sub(r"[\s()-]", "", value.strip())
    if not _PHONE.match(phone):
        raise ValueError(f"invalid phone number: {value!r}")
    return phone


def normalize_social_provider(value: str) -> str:
    provider = value.strip().lower()
    if provider not in SOCIAL_PROVIDERS:
        raise ValueError(f"unsupported social provider: {value!r}")
    return provider


def normalize_social_handle(value: str) -> str:
    handle = value.strip()
    if not handle or len(handle) > 255:
        raise ValueError("social handle must be between 1 and 255 characters")
    return handle


# --- contacts ----------------------------------------------------------------


@register_source("local_app")
class UserContact(DefaultTimestampMixin, ActiveRecord):
    """Phone as a verified login identifier."""

    @classmethod
    def table_name(cls):
        return "app_user_contacts"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    phone: Annotated[
        Optional[str],
        UseSqlType(VarCharType(length=32)),
        UseConstraint(ColumnUniqueConstraint),
    ] = None
    phone_verified: Annotated[
        bool,
        UseSqlType(BooleanType()),
        UseConstraint(ColumnDefaultConstraint, value=False),
    ] = False

    #: Contact data belongs to exactly one account.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserContact(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserContact`."""

    @classmethod
    def table_name(cls):
        return "app_user_contacts"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    phone: Annotated[
        Optional[str],
        UseSqlType(VarCharType(length=32)),
        UseConstraint(ColumnUniqueConstraint),
    ] = None
    phone_verified: Annotated[
        bool,
        UseSqlType(BooleanType()),
        UseConstraint(ColumnDefaultConstraint, value=False),
    ] = False

    c: ClassVar[FieldProxy] = FieldProxy()


# --- sensitive profile -------------------------------------------------------


@register_source("local_app")
class UserSensitive(DefaultTimestampMixin, ActiveRecord):
    """National ID and address; access is deliberately not part of the profile."""

    @classmethod
    def table_name(cls):
        return "app_user_sensitive"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    national_id: Annotated[
        Optional[str],
        UseSqlType(VarCharType(length=32)),
        UseConstraint(ColumnUniqueConstraint),
    ] = None
    address: Annotated[Optional[str], UseSqlType(TextType())] = None

    #: Sensitive data belongs to exactly one account.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserSensitive(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserSensitive`."""

    @classmethod
    def table_name(cls):
        return "app_user_sensitive"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    national_id: Annotated[
        Optional[str],
        UseSqlType(VarCharType(length=32)),
        UseConstraint(ColumnUniqueConstraint),
    ] = None
    address: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


# --- registered social accounts ---------------------------------------------


@register_source("local_app")
class UserSocialAccount(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """A social handle registered for future binding; not a login link."""

    @classmethod
    def table_name(cls):
        return "app_user_social_accounts"

    user_id: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["user_id", "provider"],
            name="uq_social_user_provider",
        ),
    ]
    provider: Annotated[
        str,
        UseSqlType(VarCharType(length=32)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["provider", "handle"],
            name="uq_social_provider_handle",
        ),
    ]
    handle: Annotated[str, UseSqlType(VarCharType(length=255))]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None
    link_state: Annotated[
        str,
        UseSqlType(VarCharType(length=16)),
        UseConstraint(ColumnDefaultConstraint, value=SOCIAL_STATE_REGISTERED),
    ] = SOCIAL_STATE_REGISTERED

    #: A registration belongs to exactly one account.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserSocialAccount(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserSocialAccount`."""

    @classmethod
    def table_name(cls):
        return "app_user_social_accounts"

    user_id: Annotated[
        int,
        UseSqlType(IntegerType()),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["user_id", "provider"],
            name="uq_social_user_provider",
        ),
    ]
    provider: Annotated[
        str,
        UseSqlType(VarCharType(length=32)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["provider", "handle"],
            name="uq_social_provider_handle",
        ),
    ]
    handle: Annotated[str, UseSqlType(VarCharType(length=255))]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None
    link_state: Annotated[
        str,
        UseSqlType(VarCharType(length=16)),
        UseConstraint(ColumnDefaultConstraint, value=SOCIAL_STATE_REGISTERED),
    ] = SOCIAL_STATE_REGISTERED

    c: ClassVar[FieldProxy] = FieldProxy()


# --- helpers (sync + async twins) ---------------------------------------------


def get_contact(user, model=UserContact) -> Optional[object]:
    rows = model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


async def get_contact_async(user, model=AsyncUserContact) -> Optional[object]:
    rows = await model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


def find_by_phone(phone: str, model=UserContact):
    """The user whose verified phone is *phone*, or ``None``."""
    from rhosocial.user.identity.models import User

    rows = model.query().where(model.c.phone == phone).all()
    if not rows or not rows[0].phone_verified:
        return None
    return User.find_one(rows[0].user_id)


async def find_by_phone_async(phone: str, model=AsyncUserContact):
    """Async twin of :func:`find_by_phone`."""
    from rhosocial.user.identity.models import AsyncUser

    rows = await model.query().where(model.c.phone == phone).all()
    if not rows or not rows[0].phone_verified:
        return None
    return await AsyncUser.find_one(rows[0].user_id)


def ensure_contact(
    user,
    *,
    phone: Optional[str] = None,
    phone_verified: Optional[bool] = None,
    model=UserContact,
):
    row = get_contact(user, model=model)
    if row is None:
        row = model(user_id=user.id)
    if phone is not None:
        row.phone = normalize_phone(phone)
    if phone_verified is not None:
        row.phone_verified = phone_verified
    row.save()
    return row


async def ensure_contact_async(
    user,
    *,
    phone: Optional[str] = None,
    phone_verified: Optional[bool] = None,
    model=AsyncUserContact,
):
    row = await get_contact_async(user, model=model)
    if row is None:
        row = model(user_id=user.id)
    if phone is not None:
        row.phone = normalize_phone(phone)
    if phone_verified is not None:
        row.phone_verified = phone_verified
    await row.save()
    return row


def get_sensitive(user, model=UserSensitive) -> Optional[object]:
    rows = model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


async def get_sensitive_async(user, model=AsyncUserSensitive) -> Optional[object]:
    rows = await model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


def list_social_accounts(user, model=UserSocialAccount):
    return model.query().where(model.c.user_id == user.id).all()


async def list_social_accounts_async(user, model=AsyncUserSocialAccount):
    return await model.query().where(model.c.user_id == user.id).all()


def register_social_account(
    user,
    provider: str,
    handle: str,
    display_name: Optional[str] = None,
    model=UserSocialAccount,
):
    """Register or update one handle; it is not an authentication link."""
    provider = normalize_social_provider(provider)
    handle = normalize_social_handle(handle)
    rows = (
        model.query()
        .where(model.c.user_id == user.id)
        .where(model.c.provider == provider)
        .all()
    )
    row = (
        rows[0]
        if rows
        else model(
            user_id=user.id, provider=provider, handle=handle, display_name=display_name
        )
    )
    row.handle = handle
    row.display_name = display_name
    row.link_state = SOCIAL_STATE_REGISTERED
    row.save()
    return row


async def register_social_account_async(
    user,
    provider: str,
    handle: str,
    display_name: Optional[str] = None,
    model=AsyncUserSocialAccount,
):
    """Async twin of :func:`register_social_account`."""
    provider = normalize_social_provider(provider)
    handle = normalize_social_handle(handle)
    rows = await (
        model.query()
        .where(model.c.user_id == user.id)
        .where(model.c.provider == provider)
        .all()
    )
    row = (
        rows[0]
        if rows
        else model(
            user_id=user.id, provider=provider, handle=handle, display_name=display_name
        )
    )
    row.handle = handle
    row.display_name = display_name
    row.link_state = SOCIAL_STATE_REGISTERED
    await row.save()
    return row


def mask_national_id(value: Optional[str]) -> str:
    """Show only the last four characters of a national ID."""
    if not value:
        return ""
    return "*" * max(0, len(value) - 4) + value[-4:]


# --- application registration -------------------------------------------------


def _purge_contacts(user) -> int:
    removed = 0
    for model in (UserContact, UserSensitive, UserSocialAccount):
        removed += model.query().where(model.c.user_id == user.id).delete_all()
    return removed


async def _purge_contacts_async(user) -> int:
    removed = 0
    for model in (AsyncUserContact, AsyncUserSensitive, AsyncUserSocialAccount):
        removed += await model.query().where(model.c.user_id == user.id).delete_all()
    return removed


register_purge_hooks(_purge_contacts, _purge_contacts_async)

__all__ = [
    "SOCIAL_PROVIDERS",
    "SOCIAL_STATE_REGISTERED",
    "UserContact",
    "AsyncUserContact",
    "UserSensitive",
    "AsyncUserSensitive",
    "UserSocialAccount",
    "AsyncUserSocialAccount",
    "normalize_phone",
    "normalize_social_provider",
    "normalize_social_handle",
    "mask_national_id",
    "get_contact",
    "get_contact_async",
    "find_by_phone",
    "find_by_phone_async",
    "ensure_contact",
    "ensure_contact_async",
    "get_sensitive",
    "get_sensitive_async",
    "list_social_accounts",
    "list_social_accounts_async",
    "register_social_account",
    "register_social_account_async",
]
