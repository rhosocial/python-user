# src/rhosocial/user/app/local/auth.py
"""Local credentials, revocable sessions and personal access tokens.

The local identity system keeps only irreversible hashes of bearer secrets:
a browser session cookie carries a random opaque token and ``user_sessions``
stores its SHA-256 digest; a personal access token is shown once and only its
digest is stored. Both records expire and can be revoked, and every lookup
re-checks the owning account's status so a disabled account is refused even
when an old credential still exists.

Passwords live in the framework's ``password_auths`` table
(:mod:`rhosocial.user.identity.password`). Login failures are throttled per
normalized account identifier, also stored by digest, and every failure
returns the same error to the caller.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated, ClassVar, Optional

from rhosocial.activerecord.backend.expression import ColumnUniqueConstraint
from rhosocial.activerecord.backend.expression.types import (
    IntegerType,
    TextType,
    TimestampType,
    VarCharType,
)
from rhosocial.activerecord.base import UseConstraint, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import DefaultTimestampMixin, IntegerPKMixin
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from rhosocial.user._sources import register_source
from rhosocial.user.identity.deletion import register_purge_hooks
from rhosocial.user.identity.models import AsyncUser, User
from rhosocial.user.identity.password import (
    check_password,
    check_password_async,
    set_password,
    set_password_async,
)

from .profile import (
    find_by_email,
    find_by_email_async,
    find_by_username,
    find_by_username_async,
    user_info,
    user_info_async,
)

DEFAULT_PASSWORD_MIN_LENGTH = 8
DISABLED_STATUS = "disabled"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def hash_token(raw: str) -> str:
    """Return the SHA-256 hex digest stored for a bearer secret."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _throttle_key(identifier: str) -> str:
    normalized = identifier.strip().casefold()
    return hashlib.sha256(f"login:{normalized}".encode("utf-8")).hexdigest()


class AuthError(Exception):
    """Base class for local authentication refusals."""


class InvalidCredentialsError(AuthError):
    """Unknown account or wrong password; never says which one."""


class AccountDisabledError(AuthError):
    """The password was valid but the account is disabled."""


class LoginThrottledError(AuthError):
    """Too many failed attempts for this account identifier."""


class SessionInvalidError(AuthError):
    """The session token is unknown, expired or revoked."""


class TokenInvalidError(AuthError):
    """The access token is unknown, expired or revoked."""


class PasswordPolicyError(ValueError):
    """The new password does not satisfy the minimum length."""


@dataclass(frozen=True)
class IssuedSession:
    """The raw secrets handed to the browser once, with their stored row."""

    raw_token: str
    csrf_token: str
    session: "UserSession"


@dataclass(frozen=True)
class IssuedAccessToken:
    """A personal access token shown once with its stored row."""

    raw_token: str
    token: "UserAccessToken"


@dataclass(frozen=True)
class AuthenticatedSession:
    """A verified session and its owning user."""

    user: User
    session: "UserSession"


@dataclass(frozen=True)
class AuthenticatedAccessToken:
    """A verified personal access token and its owning user."""

    user: User
    token: "UserAccessToken"


# --- models ------------------------------------------------------------------


@register_source("local_app")
class UserSession(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One revocable browser session; stores only the token digest."""

    @classmethod
    def table_name(cls):
        return "user_sessions"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    token_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    csrf_hash: Annotated[str, UseSqlType(VarCharType(length=128))]
    expires_at: Annotated[datetime, UseSqlType(TimestampType())]
    revoked_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    last_seen_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    elevated_until: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    user_agent: Annotated[Optional[str], UseSqlType(TextType())] = None

    __foreign_keys__ = {"user_id": ("users", "id", "cascade")}

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserSession(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserSession`."""

    @classmethod
    def table_name(cls):
        return "user_sessions"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    token_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    csrf_hash: Annotated[str, UseSqlType(VarCharType(length=128))]
    expires_at: Annotated[datetime, UseSqlType(TimestampType())]
    revoked_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    last_seen_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    elevated_until: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    user_agent: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


@register_source("local_app")
class UserAccessToken(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Personal access token for API/CLI use; stores only the digest."""

    @classmethod
    def table_name(cls):
        return "user_access_tokens"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    name: Annotated[str, UseSqlType(VarCharType(length=128))]
    token_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    scopes: Annotated[str, UseSqlType(TextType())] = ""
    expires_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    revoked_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    last_used_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    __foreign_keys__ = {"user_id": ("users", "id", "cascade")}

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncUserAccessToken(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`UserAccessToken`."""

    @classmethod
    def table_name(cls):
        return "user_access_tokens"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    name: Annotated[str, UseSqlType(VarCharType(length=128))]
    token_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    scopes: Annotated[str, UseSqlType(TextType())] = ""
    expires_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    revoked_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None
    last_used_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


@register_source("local_app")
class LoginThrottle(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Failure counter for one hashed account identifier."""

    @classmethod
    def table_name(cls):
        return "user_login_throttles"

    key_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    failures: Annotated[int, UseSqlType(IntegerType())] = 0
    window_started_at: Annotated[datetime, UseSqlType(TimestampType())]
    locked_until: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncLoginThrottle(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`LoginThrottle`."""

    @classmethod
    def table_name(cls):
        return "user_login_throttles"

    key_hash: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    failures: Annotated[int, UseSqlType(IntegerType())] = 0
    window_started_at: Annotated[datetime, UseSqlType(TimestampType())]
    locked_until: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


# --- helpers -----------------------------------------------------------------


def _disabled(user) -> bool:
    info = user_info(user)
    return info is not None and info.status == DISABLED_STATUS


async def _disabled_async(user) -> bool:
    info = await user_info_async(user)
    return info is not None and info.status == DISABLED_STATUS


def _row_expired(row, now: datetime, *, check_revoked: bool = True) -> bool:
    if check_revoked and getattr(row, "revoked_at", None) is not None:
        return True
    expires = _aware(getattr(row, "expires_at", None))
    return expires is not None and expires <= now


# --- sessions (sync) ---------------------------------------------------------


def create_session(
    user,
    *,
    ttl_seconds: int = 3600,
    user_agent: Optional[str] = None,
    now: Optional[datetime] = None,
) -> IssuedSession:
    """Issue a fresh session token; only its digest is persisted."""
    issued_at = now or _now()
    raw = f"rs_s_{secrets.token_urlsafe(32)}"
    csrf = f"rs_c_{secrets.token_urlsafe(24)}"
    row = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw),
        csrf_hash=hash_token(csrf),
        expires_at=issued_at + timedelta(seconds=ttl_seconds),
        user_agent=user_agent,
    )
    row.save()
    return IssuedSession(raw_token=raw, csrf_token=csrf, session=row)


def get_session(raw_token: str) -> Optional[UserSession]:
    if not raw_token:
        return None
    rows = (
        UserSession.query()
        .where(UserSession.c.token_hash == hash_token(raw_token))
        .all()
    )
    return rows[0] if rows else None


def authenticate_session(
    raw_token: str, *, now: Optional[datetime] = None
) -> Optional[AuthenticatedSession]:
    """Resolve a session token to a user, refusing expired/revoked/disabled."""
    at = now or _now()
    row = get_session(raw_token)
    if row is None or _row_expired(row, at):
        return None
    user = User.find_one(row.user_id)
    if user is None or _disabled(user):
        return None
    last_seen = _aware(row.last_seen_at)
    if last_seen is None or (at - last_seen).total_seconds() >= 60:
        row.last_seen_at = at
        row.save()
    return AuthenticatedSession(user=user, session=row)


def revoke_session(raw_token: str, *, now: Optional[datetime] = None) -> bool:
    row = get_session(raw_token)
    if row is None:
        return False
    if row.revoked_at is None:
        row.revoked_at = now or _now()
        row.save()
    return True


def revoke_session_by_id(
    session_id: int, *, user_id: Optional[int] = None, now: Optional[datetime] = None
) -> bool:
    row = UserSession.find_one(session_id)
    if row is None or (user_id is not None and row.user_id != user_id):
        return False
    if row.revoked_at is None:
        row.revoked_at = now or _now()
        row.save()
    return True


def revoke_other_sessions(
    user_id: int,
    keep_session_id: Optional[int] = None,
    *,
    now: Optional[datetime] = None,
) -> int:
    at = now or _now()
    count = 0
    for row in UserSession.query().where(UserSession.c.user_id == user_id).all():
        if keep_session_id is not None and row.id == keep_session_id:
            continue
        if row.revoked_at is None:
            row.revoked_at = at
            row.save()
            count += 1
    return count


def list_user_sessions(
    user_id: int, *, now: Optional[datetime] = None
) -> list[UserSession]:
    at = now or _now()
    rows = UserSession.query().where(UserSession.c.user_id == user_id).all()
    return [row for row in rows if not _row_expired(row, at)]


# --- sessions (async) --------------------------------------------------------


async def create_session_async(
    user,
    *,
    ttl_seconds: int = 3600,
    user_agent: Optional[str] = None,
    now: Optional[datetime] = None,
) -> IssuedSession:
    """Async twin of :func:`create_session`."""
    issued_at = now or _now()
    raw = f"rs_s_{secrets.token_urlsafe(32)}"
    csrf = f"rs_c_{secrets.token_urlsafe(24)}"
    row = AsyncUserSession(
        user_id=user.id,
        token_hash=hash_token(raw),
        csrf_hash=hash_token(csrf),
        expires_at=issued_at + timedelta(seconds=ttl_seconds),
        user_agent=user_agent,
    )
    await row.save()
    return IssuedSession(raw_token=raw, csrf_token=csrf, session=row)


async def get_session_async(raw_token: str) -> Optional[AsyncUserSession]:
    if not raw_token:
        return None
    rows = await (
        AsyncUserSession.query()
        .where(AsyncUserSession.c.token_hash == hash_token(raw_token))
        .all()
    )
    return rows[0] if rows else None


async def authenticate_session_async(
    raw_token: str, *, now: Optional[datetime] = None
) -> Optional[AuthenticatedSession]:
    """Async twin of :func:`authenticate_session`."""
    at = now or _now()
    row = await get_session_async(raw_token)
    if row is None or _row_expired(row, at):
        return None
    user = await AsyncUser.find_one(row.user_id)
    if user is None or await _disabled_async(user):
        return None
    last_seen = _aware(row.last_seen_at)
    if last_seen is None or (at - last_seen).total_seconds() >= 60:
        row.last_seen_at = at
        await row.save()
    return AuthenticatedSession(user=user, session=row)


async def revoke_session_async(
    raw_token: str, *, now: Optional[datetime] = None
) -> bool:
    row = await get_session_async(raw_token)
    if row is None:
        return False
    if row.revoked_at is None:
        row.revoked_at = now or _now()
        await row.save()
    return True


async def revoke_session_by_id_async(
    session_id: int, *, user_id: Optional[int] = None, now: Optional[datetime] = None
) -> bool:
    row = await AsyncUserSession.find_one(session_id)
    if row is None or (user_id is not None and row.user_id != user_id):
        return False
    if row.revoked_at is None:
        row.revoked_at = now or _now()
        await row.save()
    return True


async def revoke_other_sessions_async(
    user_id: int,
    keep_session_id: Optional[int] = None,
    *,
    now: Optional[datetime] = None,
) -> int:
    at = now or _now()
    count = 0
    rows = await (
        AsyncUserSession.query().where(AsyncUserSession.c.user_id == user_id).all()
    )
    for row in rows:
        if keep_session_id is not None and row.id == keep_session_id:
            continue
        if row.revoked_at is None:
            row.revoked_at = at
            await row.save()
            count += 1
    return count


async def list_user_sessions_async(
    user_id: int, *, now: Optional[datetime] = None
) -> list[AsyncUserSession]:
    at = now or _now()
    rows = await (
        AsyncUserSession.query().where(AsyncUserSession.c.user_id == user_id).all()
    )
    return [row for row in rows if not _row_expired(row, at)]


# --- personal access tokens (sync) -------------------------------------------


def _validate_token_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned or len(cleaned) > 128:
        raise ValueError("token name must be between 1 and 128 characters")
    return cleaned


def split_scopes(scopes) -> tuple[str, ...]:
    """The normalized scope names of a stored value or an iterable."""
    return tuple(_normalize_scopes(scopes).split())


def _normalize_scopes(scopes) -> str:
    if scopes is None:
        return ""
    if isinstance(scopes, str):
        parts = scopes.replace(",", " ").split()
    else:
        parts = []
        for item in scopes:
            parts.extend(str(item).replace(",", " ").split())
    return " ".join(dict.fromkeys(parts))


@dataclass(frozen=True)
class TokenInfo:
    """Presentation projection of a stored token (never includes the secret)."""

    id: int
    name: str
    scopes: str
    expires_at: Optional[datetime]
    revoked_at: Optional[datetime]
    last_used_at: Optional[datetime]
    created_at: Optional[datetime]


def _token_info(row) -> TokenInfo:
    return TokenInfo(
        id=row.id,
        name=row.name,
        scopes=row.scopes or "",
        expires_at=_aware(row.expires_at),
        revoked_at=_aware(row.revoked_at),
        last_used_at=_aware(row.last_used_at),
        created_at=_aware(getattr(row, "created_at", None)),
    )


def create_access_token(
    user,
    name: str,
    *,
    scopes=(),
    expires_in_seconds: Optional[int] = None,
    now: Optional[datetime] = None,
) -> IssuedAccessToken:
    """Create a personal access token; the raw value is returned only here."""
    cleaned = _validate_token_name(name)
    at = now or _now()
    raw = f"rs_t_{secrets.token_urlsafe(32)}"
    expires_at = (
        at + timedelta(seconds=expires_in_seconds)
        if expires_in_seconds and expires_in_seconds > 0
        else None
    )
    row = UserAccessToken(
        user_id=user.id,
        name=cleaned,
        token_hash=hash_token(raw),
        scopes=_normalize_scopes(scopes),
        expires_at=expires_at,
    )
    row.save()
    return IssuedAccessToken(raw_token=raw, token=row)


def get_access_token(raw_token: str) -> Optional[UserAccessToken]:
    if not raw_token:
        return None
    rows = (
        UserAccessToken.query()
        .where(UserAccessToken.c.token_hash == hash_token(raw_token))
        .all()
    )
    return rows[0] if rows else None


def authenticate_access_token(
    raw_token: str, *, now: Optional[datetime] = None
) -> Optional[AuthenticatedAccessToken]:
    at = now or _now()
    row = get_access_token(raw_token)
    if row is None or _row_expired(row, at):
        return None
    user = User.find_one(row.user_id)
    if user is None or _disabled(user):
        return None
    row.last_used_at = at
    row.save()
    return AuthenticatedAccessToken(user=user, token=row)


def list_user_access_tokens(
    user_id: int, *, now: Optional[datetime] = None
) -> list[TokenInfo]:
    at = now or _now()
    rows = UserAccessToken.query().where(UserAccessToken.c.user_id == user_id).all()
    return [_token_info(row) for row in rows if not _row_expired(row, at)]


def revoke_access_token(
    token_id: int, *, user_id: Optional[int] = None, now: Optional[datetime] = None
) -> bool:
    row = UserAccessToken.find_one(token_id)
    if row is None or (user_id is not None and row.user_id != user_id):
        return False
    if row.revoked_at is None:
        row.revoked_at = now or _now()
        row.save()
    return True


# --- personal access tokens (async) ------------------------------------------


async def create_access_token_async(
    user,
    name: str,
    *,
    scopes=(),
    expires_in_seconds: Optional[int] = None,
    now: Optional[datetime] = None,
) -> IssuedAccessToken:
    cleaned = _validate_token_name(name)
    at = now or _now()
    raw = f"rs_t_{secrets.token_urlsafe(32)}"
    expires_at = (
        at + timedelta(seconds=expires_in_seconds)
        if expires_in_seconds and expires_in_seconds > 0
        else None
    )
    row = AsyncUserAccessToken(
        user_id=user.id,
        name=cleaned,
        token_hash=hash_token(raw),
        scopes=_normalize_scopes(scopes),
        expires_at=expires_at,
    )
    await row.save()
    return IssuedAccessToken(raw_token=raw, token=row)


async def get_access_token_async(raw_token: str) -> Optional[AsyncUserAccessToken]:
    if not raw_token:
        return None
    rows = await (
        AsyncUserAccessToken.query()
        .where(AsyncUserAccessToken.c.token_hash == hash_token(raw_token))
        .all()
    )
    return rows[0] if rows else None


async def authenticate_access_token_async(
    raw_token: str, *, now: Optional[datetime] = None
) -> Optional[AuthenticatedAccessToken]:
    at = now or _now()
    row = await get_access_token_async(raw_token)
    if row is None or _row_expired(row, at):
        return None
    user = await AsyncUser.find_one(row.user_id)
    if user is None or await _disabled_async(user):
        return None
    row.last_used_at = at
    await row.save()
    return AuthenticatedAccessToken(user=user, token=row)


async def list_user_access_tokens_async(
    user_id: int, *, now: Optional[datetime] = None
) -> list[TokenInfo]:
    at = now or _now()
    rows = await (
        AsyncUserAccessToken.query()
        .where(AsyncUserAccessToken.c.user_id == user_id)
        .all()
    )
    return [_token_info(row) for row in rows if not _row_expired(row, at)]


async def revoke_access_token_async(
    token_id: int, *, user_id: Optional[int] = None, now: Optional[datetime] = None
) -> bool:
    row = await AsyncUserAccessToken.find_one(token_id)
    if row is None or (user_id is not None and row.user_id != user_id):
        return False
    if row.revoked_at is None:
        row.revoked_at = now or _now()
        await row.save()
    return True


# --- login throttling (sync) -------------------------------------------------


def _locked(row, now: datetime) -> bool:
    locked_until = _aware(row.locked_until)
    return locked_until is not None and locked_until > now


def is_login_throttled(identifier: str, *, now: Optional[datetime] = None) -> bool:
    at = now or _now()
    rows = (
        LoginThrottle.query()
        .where(LoginThrottle.c.key_hash == _throttle_key(identifier))
        .all()
    )
    return bool(rows) and _locked(rows[0], at)


def _record_failure(
    identifier: str,
    *,
    max_failures: int,
    window_seconds: int,
    lockout_seconds: int,
    now: Optional[datetime] = None,
) -> None:
    at = now or _now()
    key = _throttle_key(identifier)
    rows = LoginThrottle.query().where(LoginThrottle.c.key_hash == key).all()
    row = rows[0] if rows else None
    if row is None:
        row = LoginThrottle(
            key_hash=key,
            failures=1,
            window_started_at=at,
            locked_until=(
                (at + timedelta(seconds=lockout_seconds)) if max_failures <= 1 else None
            ),
        )
    else:
        started = _aware(row.window_started_at) or at
        if (at - started).total_seconds() >= window_seconds:
            row.failures = 1
            row.window_started_at = at
            row.locked_until = None
        else:
            row.failures = (row.failures or 0) + 1
        if row.failures >= max_failures:
            row.locked_until = at + timedelta(seconds=lockout_seconds)
    row.save()


def _clear_failures(identifier: str) -> None:
    LoginThrottle.query().where(
        LoginThrottle.c.key_hash == _throttle_key(identifier)
    ).delete_all()


def login(
    identifier: str,
    password: str,
    *,
    ttl_seconds: int = 3600,
    max_failures: int = 5,
    window_seconds: int = 900,
    lockout_seconds: int = 300,
    user_agent: Optional[str] = None,
    now: Optional[datetime] = None,
) -> IssuedSession:
    """Verify a password and open a session, with uniform error semantics."""
    at = now or _now()
    if is_login_throttled(identifier, now=at):
        raise LoginThrottledError("too many sign-in attempts")
    user = find_by_username(identifier) or find_by_email(identifier)
    if user is None or not check_password(user, password):
        _record_failure(
            identifier,
            max_failures=max_failures,
            window_seconds=window_seconds,
            lockout_seconds=lockout_seconds,
            now=at,
        )
        raise InvalidCredentialsError("incorrect username or password")
    if _disabled(user):
        raise AccountDisabledError("account is disabled")
    _clear_failures(identifier)
    return create_session(user, ttl_seconds=ttl_seconds, user_agent=user_agent, now=at)


# --- login throttling (async) ------------------------------------------------


async def is_login_throttled_async(
    identifier: str, *, now: Optional[datetime] = None
) -> bool:
    at = now or _now()
    rows = await (
        AsyncLoginThrottle.query()
        .where(AsyncLoginThrottle.c.key_hash == _throttle_key(identifier))
        .all()
    )
    return bool(rows) and _locked(rows[0], at)


async def _record_failure_async(
    identifier: str,
    *,
    max_failures: int,
    window_seconds: int,
    lockout_seconds: int,
    now: Optional[datetime] = None,
) -> None:
    at = now or _now()
    key = _throttle_key(identifier)
    rows = await (
        AsyncLoginThrottle.query().where(AsyncLoginThrottle.c.key_hash == key).all()
    )
    row = rows[0] if rows else None
    if row is None:
        row = AsyncLoginThrottle(
            key_hash=key,
            failures=1,
            window_started_at=at,
            locked_until=(
                (at + timedelta(seconds=lockout_seconds)) if max_failures <= 1 else None
            ),
        )
    else:
        started = _aware(row.window_started_at) or at
        if (at - started).total_seconds() >= window_seconds:
            row.failures = 1
            row.window_started_at = at
            row.locked_until = None
        else:
            row.failures = (row.failures or 0) + 1
        if row.failures >= max_failures:
            row.locked_until = at + timedelta(seconds=lockout_seconds)
    await row.save()


async def _clear_failures_async(identifier: str) -> None:
    await (
        AsyncLoginThrottle.query()
        .where(AsyncLoginThrottle.c.key_hash == _throttle_key(identifier))
        .delete_all()
    )


async def login_async(
    identifier: str,
    password: str,
    *,
    ttl_seconds: int = 3600,
    max_failures: int = 5,
    window_seconds: int = 900,
    lockout_seconds: int = 300,
    user_agent: Optional[str] = None,
    now: Optional[datetime] = None,
) -> IssuedSession:
    """Async twin of :func:`login`."""
    at = now or _now()
    if await is_login_throttled_async(identifier, now=at):
        raise LoginThrottledError("too many sign-in attempts")
    user = await find_by_username_async(identifier) or await find_by_email_async(
        identifier
    )
    if user is None or not await check_password_async(user, password):
        await _record_failure_async(
            identifier,
            max_failures=max_failures,
            window_seconds=window_seconds,
            lockout_seconds=lockout_seconds,
            now=at,
        )
        raise InvalidCredentialsError("incorrect username or password")
    if await _disabled_async(user):
        raise AccountDisabledError("account is disabled")
    await _clear_failures_async(identifier)
    return await create_session_async(
        user, ttl_seconds=ttl_seconds, user_agent=user_agent, now=at
    )


# --- password changes and step-up --------------------------------------------


def _check_new_password(password: str, minimum: int) -> None:
    if len(password or "") < minimum:
        raise PasswordPolicyError(f"password must be at least {minimum} characters")


def change_password(
    user,
    current_password: str,
    new_password: str,
    *,
    minimum_length: int = DEFAULT_PASSWORD_MIN_LENGTH,
) -> bool:
    """Change the password after verifying the current one."""
    if not check_password(user, current_password):
        raise InvalidCredentialsError("current password is incorrect")
    _check_new_password(new_password, minimum_length)
    set_password(user, new_password)
    return True


async def change_password_async(
    user,
    current_password: str,
    new_password: str,
    *,
    minimum_length: int = DEFAULT_PASSWORD_MIN_LENGTH,
) -> bool:
    if not await check_password_async(user, current_password):
        raise InvalidCredentialsError("current password is incorrect")
    _check_new_password(new_password, minimum_length)
    await set_password_async(user, new_password)
    return True


def elevate_session(
    session: UserSession,
    password: str,
    *,
    ttl_seconds: int = 900,
    now: Optional[datetime] = None,
) -> bool:
    """Re-verify the user's password and mark the session stepped-up."""
    user = User.find_one(session.user_id)
    if user is None or _disabled(user) or not check_password(user, password):
        return False
    session.elevated_until = (now or _now()) + timedelta(seconds=ttl_seconds)
    session.save()
    return True


async def elevate_session_async(
    session: AsyncUserSession,
    password: str,
    *,
    ttl_seconds: int = 900,
    now: Optional[datetime] = None,
) -> bool:
    user = await AsyncUser.find_one(session.user_id)
    if (
        user is None
        or await _disabled_async(user)
        or not await check_password_async(user, password)
    ):
        return False
    session.elevated_until = (now or _now()) + timedelta(seconds=ttl_seconds)
    await session.save()
    return True


def is_elevated(session, *, now: Optional[datetime] = None) -> bool:
    """Whether the session has unexpired step-up evidence."""
    until = _aware(getattr(session, "elevated_until", None))
    return until is not None and until > (now or _now())


# --- application lifecycle hooks ---------------------------------------------


def _purge_credentials(user) -> int:
    sessions = UserSession.query().where(UserSession.c.user_id == user.id).delete_all()
    tokens = (
        UserAccessToken.query().where(UserAccessToken.c.user_id == user.id).delete_all()
    )
    return int(sessions) + int(tokens)


async def _purge_credentials_async(user) -> int:
    sessions = await (
        AsyncUserSession.query()
        .where(AsyncUserSession.c.user_id == user.id)
        .delete_all()
    )
    tokens = await (
        AsyncUserAccessToken.query()
        .where(AsyncUserAccessToken.c.user_id == user.id)
        .delete_all()
    )
    return int(sessions) + int(tokens)


register_purge_hooks(_purge_credentials, _purge_credentials_async)


__all__ = [
    "AccountDisabledError",
    "AsyncLoginThrottle",
    "AsyncUserAccessToken",
    "AsyncUserSession",
    "AuthError",
    "AuthenticatedAccessToken",
    "AuthenticatedSession",
    "DEFAULT_PASSWORD_MIN_LENGTH",
    "InvalidCredentialsError",
    "IssuedAccessToken",
    "IssuedSession",
    "LoginThrottle",
    "LoginThrottledError",
    "PasswordPolicyError",
    "SessionInvalidError",
    "TokenInfo",
    "TokenInvalidError",
    "UserAccessToken",
    "UserSession",
    "authenticate_access_token",
    "authenticate_access_token_async",
    "authenticate_session",
    "authenticate_session_async",
    "change_password",
    "change_password_async",
    "create_access_token",
    "create_access_token_async",
    "create_session",
    "create_session_async",
    "elevate_session",
    "elevate_session_async",
    "get_access_token",
    "get_access_token_async",
    "get_session",
    "get_session_async",
    "hash_token",
    "is_elevated",
    "is_login_throttled",
    "is_login_throttled_async",
    "list_user_access_tokens",
    "list_user_access_tokens_async",
    "list_user_sessions",
    "list_user_sessions_async",
    "login",
    "login_async",
    "revoke_access_token",
    "revoke_access_token_async",
    "revoke_other_sessions",
    "revoke_other_sessions_async",
    "revoke_session",
    "revoke_session_async",
    "revoke_session_by_id",
    "revoke_session_by_id_async",
    "split_scopes",
]
