# src/rhosocial/user/models/identity/password.py
"""Password credentials — optional simple-auth module.

Adopt-by-import: importing this module registers the ``password_auths``
table and provides ``set_password`` / ``check_password`` helpers.

Hash format is self-describing and versioned
(``scrypt$N$r$p$<salt_b64>$<hash_b64>``) so algorithm upgrades never require
a schema migration — re-hash row by row. Rotation appends a new active row
and deactivates predecessors, so credential history stays in-table
(auditable without extra machinery).

One active credential per user is enforced by the service (rotation closes
the previous row inside the same transaction); a partial unique index would
be PG/SQLite-only, so it is not part of the schema.
"""

import asyncio
import base64
import hashlib
import hmac
from datetime import datetime, timezone
from typing import ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.base import (
    UseConstraint,
    UseSqlType,
)
from rhosocial.activerecord.backend.expression import (
    ColumnDefaultConstraint,
)
from rhosocial.activerecord.backend.expression.types import (
    BooleanType, IntegerType, TextType, TimestampType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from ..._sources import register_source
from ...events import emit, emit_async
from ...identity.session import AsyncSessionEpoch, SessionEpoch

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P, _DKLEN = 16384, 8, 1, 32


# --- pure hash primitives (no DB) -----------------------------------------

def hash_secret(password: str) -> str:
    """Hash a plaintext password into the versioned scrypt string format."""
    salt = hashlib.sha256(str(datetime.now(timezone.utc).timestamp())
                          .encode() + password.encode()).digest()[:16]
    digest = hashlib.scrypt(password.encode(), salt=salt,
                            n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
                            dklen=_DKLEN)
    return (f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}"
            f"${base64.b64encode(salt).decode()}"
            f"${base64.b64encode(digest).decode()}")


def verify_secret(password: str, encoded: str) -> bool:
    """Constant-time verification of *password* against *encoded*."""
    try:
        algo, n, r, p, salt_b64, hash_b64 = encoded.split("$")
        if algo != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        digest = hashlib.scrypt(password.encode(), salt=salt,
                                n=int(n), r=int(r), p=int(p),
                                dklen=len(expected))
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


# --- models -----------------------------------------------------------------

@register_source("identity")
class PasswordAuth(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """A password credential for one user (rotation keeps history rows)."""
    @classmethod
    def table_name(cls):
        return "password_auths"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    secret_hash: Annotated[str, UseSqlType(TextType())]
    is_active: Annotated[
        bool,
        UseSqlType(BooleanType()),
        UseConstraint(ColumnDefaultConstraint, value=True),
    ] = True
    last_used_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    #: A credential is worthless without its account.
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
    }

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncPasswordAuth(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`PasswordAuth`."""
    @classmethod
    def table_name(cls):
        return "password_auths"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    secret_hash: Annotated[str, UseSqlType(TextType())]
    is_active: Annotated[
        bool,
        UseSqlType(BooleanType()),
        UseConstraint(ColumnDefaultConstraint, value=True),
    ] = True
    last_used_at: Annotated[Optional[datetime], UseSqlType(TimestampType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _active_credentials(user):
    return (PasswordAuth.query()
            .where(PasswordAuth.c.user_id == user.id)
            .where(PasswordAuth.c.is_active == True)  # noqa: E712
            .all())


def set_password(user, password: str) -> PasswordAuth:
    """Rotate the active password credential for *user* (history preserved).

    The previous active row is deactivated; a new row carries the new hash.
    Both writes run in one transaction so a failure never leaves two active
    credentials behind. The account's ``session_epoch`` moves forward in the
    same transaction: every cookie signed under the old password stops
    matching the row and is refused on its next use.
    """
    backend = PasswordAuth.backend()
    with backend.transaction():
        for row in _active_credentials(user):
            row.is_active = False
            row.save()
        cred = PasswordAuth(user_id=user.id,
                            secret_hash=hash_secret(password))
        cred.save()
        SessionEpoch.bump(user)
    emit("credential.rotated", entity_type="credential",
         entity_id=cred.id, actor_user_id=user.id,
         after={"user_id": user.id, "is_active": True})
    return cred


def check_password(user, password: str) -> bool:
    """Verify *password* against the user's active credential(s)."""
    for row in _active_credentials(user):
        if verify_secret(password, row.secret_hash):
            row.last_used_at = _now()
            row.save()
            return True
    return False


async def _active_credentials_async(user):
    return await (AsyncPasswordAuth.query()
                  .where(AsyncPasswordAuth.c.user_id == user.id)
                  .where(AsyncPasswordAuth.c.is_active == True)  # noqa: E712
                  .all())


async def set_password_async(user, password: str) -> AsyncPasswordAuth:
    """Async twin of :func:`set_password`."""
    backend = AsyncPasswordAuth.backend()
    async with backend.transaction():
        for row in await _active_credentials_async(user):
            row.is_active = False
            await row.save()
        cred = AsyncPasswordAuth(
            user_id=user.id,
            secret_hash=await asyncio.to_thread(hash_secret, password))
        await cred.save()
        await AsyncSessionEpoch.bump(user)
    await emit_async("credential.rotated", entity_type="credential",
                     entity_id=cred.id, actor_user_id=user.id,
                     after={"user_id": user.id, "is_active": True})
    return cred


async def check_password_async(user, password: str) -> bool:
    """Async twin of :func:`check_password`."""
    for row in await _active_credentials_async(user):
        if await asyncio.to_thread(verify_secret, password, row.secret_hash):
            row.last_used_at = _now()
            await row.save()
            return True
    return False
