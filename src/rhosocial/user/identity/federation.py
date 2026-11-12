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

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, TimestampType, VarCharType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from .._ddl import create_table, register_table, pk, not_null, unique


# --- models -----------------------------------------------------------------

class ExternalIdentity(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Link between an external provider subject and a local user."""
    @classmethod
    def table_name(cls):
        return "external_identities"

    id: Optional[int] = None
    user_id: int
    provider: str
    subject: str
    display_name: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncExternalIdentity(
    IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord
):
    """Async twin of :class:`ExternalIdentity`."""
    @classmethod
    def table_name(cls):
        return "external_identities"

    id: Optional[int] = None
    user_id: int
    provider: str
    subject: str
    display_name: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()


@register_table("external_identities", "identity")
def create_external_identities_table(
    dialect, table_name: str = "external_identities"
):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "id", IntegerType(dialect),
                         constraints=pk(dialect)),
        ColumnDefinition(dialect, "user_id", IntegerType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "provider", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        # Bounded, not Text: it takes part in the UNIQUE below, and
        # MySQL/MariaDB refuse TEXT in a key.
        ColumnDefinition(dialect, "subject", VarCharType(dialect, 255),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "display_name", TextType(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[
        unique(dialect, "provider", "subject"),
    ])


# --- helpers (DB-backed; sync + async twins) -------------------------------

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
