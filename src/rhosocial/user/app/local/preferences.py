# src/rhosocial/user/app/local/preferences.py
"""Application-owned user preferences.

One row per user, keyed by ``user_id``. Values are canonical codes, never
localized labels:

- ``locale``   -- BCP 47 tag normalized to a shipped catalogue
  (``en`` / ``zh_CN`` / ``ar`` / ``fr`` / ``ru`` / ``es``);
- ``timezone`` -- IANA time zone name;
- ``currency`` -- ISO 4217 alphabetic code.

The presentation layer translates and formats these values; storing display
text here would make a language change require a data migration.
"""

import re
from datetime import datetime, timezone
from typing import Annotated, ClassVar, Optional

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # Python 3.8
    ZoneInfo = None
    ZoneInfoNotFoundError = Exception

from rhosocial.activerecord.backend.expression.types import IntegerType, VarCharType
from rhosocial.activerecord.base import UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import DefaultTimestampMixin
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from rhosocial.user._sources import register_source
from rhosocial.user.identity.deletion import register_purge_hooks

from .i18n import DEFAULT_LOCALE, normalize_locale

DEFAULT_TIMEZONE = "UTC"
DEFAULT_CURRENCY = "USD"

_CURRENCY = re.compile(r"^[A-Z]{3}$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_preference_locale(value: str) -> str:
    """Return a shipped locale for *value* or raise ``ValueError``."""
    locale = normalize_locale(value)
    if locale is None:
        raise ValueError(f"unsupported locale: {value!r}")
    return locale


def normalize_timezone(value: str) -> str:
    """Return an IANA time zone name or raise ``ValueError``."""
    name = value.strip()
    if not name:
        raise ValueError("time zone must not be empty")
    if ZoneInfo is None:  # Python 3.8 without backports.zoneinfo
        return name
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone: {value!r}") from exc
    return name


def normalize_currency(value: str) -> str:
    """Return an ISO 4217 alphabetic code or raise ``ValueError``."""
    code = value.strip().upper()
    if not _CURRENCY.match(code):
        raise ValueError(f"invalid ISO 4217 code: {value!r}")
    return code


# --- models ------------------------------------------------------------------


@register_source("local_app")
class UserPreferences(DefaultTimestampMixin, ActiveRecord):
    """Canonical preference codes for one user."""

    @classmethod
    def table_name(cls):
        return "app_user_preferences"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    locale: Annotated[str, UseSqlType(VarCharType(length=16))] = DEFAULT_LOCALE
    timezone: Annotated[str, UseSqlType(VarCharType(length=64))] = DEFAULT_TIMEZONE
    currency: Annotated[str, UseSqlType(VarCharType(length=3))] = DEFAULT_CURRENCY

    #: Preferences belong to exactly one account.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserPreferences(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserPreferences`."""

    @classmethod
    def table_name(cls):
        return "app_user_preferences"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: Annotated[int, UseSqlType(IntegerType())]
    locale: Annotated[str, UseSqlType(VarCharType(length=16))] = DEFAULT_LOCALE
    timezone: Annotated[str, UseSqlType(VarCharType(length=64))] = DEFAULT_TIMEZONE
    currency: Annotated[str, UseSqlType(VarCharType(length=3))] = DEFAULT_CURRENCY

    c: ClassVar[FieldProxy] = FieldProxy()


# --- helpers (sync + async twins) ---------------------------------------------


def get_preferences(user, model=UserPreferences) -> Optional[object]:
    """Return the preference row of *user*, or ``None``."""
    rows = model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


async def get_preferences_async(user, model=AsyncUserPreferences) -> Optional[object]:
    """Async twin of :func:`get_preferences`."""
    rows = await model.query().where(model.c.user_id == user.id).all()
    return rows[0] if rows else None


def ensure_preferences(user, model=UserPreferences):
    """Return the preference row, creating defaults on first use."""
    row = get_preferences(user, model=model)
    if row is None:
        row = model(
            user_id=user.id,
            locale=DEFAULT_LOCALE,
            timezone=DEFAULT_TIMEZONE,
            currency=DEFAULT_CURRENCY,
        )
        row.save()
    return row


async def ensure_preferences_async(user, model=AsyncUserPreferences):
    """Async twin of :func:`ensure_preferences`."""
    row = await get_preferences_async(user, model=model)
    if row is None:
        row = model(
            user_id=user.id,
            locale=DEFAULT_LOCALE,
            timezone=DEFAULT_TIMEZONE,
            currency=DEFAULT_CURRENCY,
        )
        await row.save()
    return row


def update_preferences(
    user,
    *,
    locale: Optional[str] = None,
    timezone: Optional[str] = None,
    currency: Optional[str] = None,
    model=UserPreferences,
):
    """Update canonical preference codes; ``None`` leaves a value unchanged."""
    row = ensure_preferences(user, model=model)
    if locale is not None:
        row.locale = normalize_preference_locale(locale)
    if timezone is not None:
        row.timezone = normalize_timezone(timezone)
    if currency is not None:
        row.currency = normalize_currency(currency)
    row.save()
    return row


async def update_preferences_async(
    user,
    *,
    locale: Optional[str] = None,
    timezone: Optional[str] = None,
    currency: Optional[str] = None,
    model=AsyncUserPreferences,
):
    """Async twin of :func:`update_preferences`."""
    row = await ensure_preferences_async(user, model=model)
    if locale is not None:
        row.locale = normalize_preference_locale(locale)
    if timezone is not None:
        row.timezone = normalize_timezone(timezone)
    if currency is not None:
        row.currency = normalize_currency(currency)
    await row.save()
    return row


# --- application registration -------------------------------------------------


def _purge_preferences(user) -> int:
    return (
        UserPreferences.query().where(UserPreferences.c.user_id == user.id).delete_all()
    )


async def _purge_preferences_async(user) -> int:
    return await (
        AsyncUserPreferences.query()
        .where(AsyncUserPreferences.c.user_id == user.id)
        .delete_all()
    )


register_purge_hooks(_purge_preferences, _purge_preferences_async)

__all__ = [
    "DEFAULT_TIMEZONE",
    "DEFAULT_CURRENCY",
    "UserPreferences",
    "AsyncUserPreferences",
    "normalize_preference_locale",
    "normalize_timezone",
    "normalize_currency",
    "get_preferences",
    "get_preferences_async",
    "ensure_preferences",
    "ensure_preferences_async",
    "update_preferences",
    "update_preferences_async",
]
