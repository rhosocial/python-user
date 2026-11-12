# src/rhosocial/user/identity/federation.py
"""External identity links — optional federation module.

Adopt-by-import: importing this module registers the
``external_identities`` table. One external account (provider + subject)
maps to at most one local user, enforced by
``UNIQUE(provider, subject)``.

OAuth token exchange / redirect flows belong to the application layer; this
module only stores and queries the link.
"""

from typing import ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.base import (
    IdentityAttribute,
    UseColumnAttributes,
    UseConstraint,
    UseSqlType,
)
from rhosocial.activerecord.backend.expression import (
    ColumnUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, VarCharType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from .._sources import register_source


# --- models -----------------------------------------------------------------

@register_source("identity")
class ExternalIdentity(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Link between an external provider subject and a local user."""
    @classmethod
    def table_name(cls):
        return "external_identities"

    id: Annotated[
        Optional[int],
        UseSqlType(IntegerType()),
        UseColumnAttributes(IdentityAttribute()),
    ] = None
    user_id: Annotated[int, UseSqlType(IntegerType())]
    provider: Annotated[
        str,
        UseSqlType(VarCharType(length=64)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["provider", "subject"],
            name="uq_external_identity",
        ),
    ]
    subject: Annotated[str, UseSqlType(VarCharType(length=255))]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncExternalIdentity(
    IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord
):
    """Async twin of :class:`ExternalIdentity`."""
    @classmethod
    def table_name(cls):
        return "external_identities"

    id: Annotated[
        Optional[int],
        UseSqlType(IntegerType()),
        UseColumnAttributes(IdentityAttribute()),
    ] = None
    user_id: Annotated[int, UseSqlType(IntegerType())]
    provider: Annotated[
        str,
        UseSqlType(VarCharType(length=64)),
        UseConstraint(
            ColumnUniqueConstraint,
            columns=["provider", "subject"],
            name="uq_external_identity",
        ),
    ]
    subject: Annotated[str, UseSqlType(VarCharType(length=255))]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


def _dup_exists(model, provider: str, subject: str) -> bool:
    rows = (model.query()
            .where(model.c.provider == provider)
            .where(model.c.subject == subject)
            .all())
    return bool(rows)


def link_external_identity(user, provider: str, subject: str,
                           display_name: Optional[str] = None,
                           ) -> ExternalIdentity:
    """Link *provider/subject* to *user*. Raises ValueError on duplicates."""
    if _dup_exists(ExternalIdentity, provider, subject):
        raise ValueError(
            f"external identity already linked: {provider}/{subject}")
    row = ExternalIdentity(user_id=user.id, provider=provider,
                           subject=subject, display_name=display_name)
    row.save()
    return row


async def link_external_identity_async(user, provider: str, subject: str,
                                       display_name: Optional[str] = None,
                                       ) -> AsyncExternalIdentity:
    if await _dup_exists_async(AsyncExternalIdentity, provider, subject):
        raise ValueError(
            f"external identity already linked: {provider}/{subject}")
    row = AsyncExternalIdentity(user_id=user.id, provider=provider,
                                subject=subject, display_name=display_name)
    await row.save()
    return row


async def _dup_exists_async(model, provider: str, subject: str) -> bool:
    rows = await (model.query()
                  .where(model.c.provider == provider)
                  .where(model.c.subject == subject)
                  .all())
    return bool(rows)


def find_user_by_external_identity(provider: str, subject: str):
    """Resolve the linked user, or ``None``."""
    rows = (ExternalIdentity.query()
            .where(ExternalIdentity.c.provider == provider)
            .where(ExternalIdentity.c.subject == subject)
            .all())
    if not rows:
        return None
    from .models import User
    return User.find_one(rows[0].user_id)


async def find_user_by_external_identity_async(provider: str, subject: str):
    rows = await (AsyncExternalIdentity.query()
                  .where(AsyncExternalIdentity.c.provider == provider)
                  .where(AsyncExternalIdentity.c.subject == subject)
                  .all())
    if not rows:
        return None
    from .models import AsyncUser
    return await AsyncUser.find_one(rows[0].user_id)


def list_external_identities(user) -> list:
    return (ExternalIdentity.query()
            .where(ExternalIdentity.c.user_id == user.id).all())


async def list_external_identities_async(user) -> list:
    return await (AsyncExternalIdentity.query()
                  .where(AsyncExternalIdentity.c.user_id == user.id).all())


def unlink_external_identity(user, provider: str, subject: str) -> int:
    """Remove links of *user* for provider/subject; returns removed count."""
    rows = (ExternalIdentity.query()
            .where(ExternalIdentity.c.user_id == user.id)
            .where(ExternalIdentity.c.provider == provider)
            .where(ExternalIdentity.c.subject == subject).all())
    for row in rows:
        row.delete()
    return len(rows)


async def unlink_external_identity_async(user, provider: str,
                                         subject: str) -> int:
    rows = await (AsyncExternalIdentity.query()
                  .where(AsyncExternalIdentity.c.user_id == user.id)
                  .where(AsyncExternalIdentity.c.provider == provider)
                  .where(AsyncExternalIdentity.c.subject == subject).all())
    for row in rows:
        await row.delete()
    return len(rows)
