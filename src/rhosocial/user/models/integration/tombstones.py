# src/rhosocial/user/models/integration/tombstones.py
"""Directory deletion tombstones: the only record of what is no longer there.

An updated row answers "what changed since *version*" by itself; a deleted row
cannot, because it is gone. The control plane therefore appends one row here
whenever it removes a user, a group or a membership, and every snapshot carries
the tombstones after the client's ``since``.

The table is append-only: nothing in this module updates or removes a row, and
a tombstone is not a second copy of the deleted entity -- it names it and says
when it went away, nothing more.
"""

from datetime import datetime, timezone
from typing import ClassVar

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.base import UseIndex, UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression.types import (
    TimestampTzType,
    VarCharType,
)
from rhosocial.activerecord.field import IntegerPKMixin, DefaultTimestampMixin

from ..._sources import register_source

#: The DDL domain these tables belong to.
INTEGRATION_DOMAIN = "integration"


@register_source(INTEGRATION_DOMAIN)
class DirectoryDeletionRow(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """One deleted entity, kept so a client can apply the removal."""

    @classmethod
    def table_name(cls):
        return "directory_deletions"

    entity_type: Annotated[str, UseSqlType(VarCharType(length=32))]
    entity_id: Annotated[str, UseSqlType(VarCharType(length=128))]
    occurred_at: Annotated[
        datetime,
        UseSqlType(TimestampTzType()),
        UseIndex(name="idx_directory_deletions_occurred_at", columns=["occurred_at"]),
    ]

    c: ClassVar[FieldProxy] = FieldProxy()

    @classmethod
    def record(cls, entity_type: str, entity_id: str) -> "DirectoryDeletionRow":
        """Append one tombstone for the instant this call is made (UTC)."""
        row = cls(
            entity_type=entity_type,
            entity_id=str(entity_id),
            occurred_at=datetime.now(timezone.utc),
        )
        row.save()
        return row


class AsyncDirectoryDeletionRow(
    IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord
):
    """Async twin of :class:`DirectoryDeletionRow`."""

    @classmethod
    def table_name(cls):
        return "directory_deletions"

    entity_type: Annotated[str, UseSqlType(VarCharType(length=32))]
    entity_id: Annotated[str, UseSqlType(VarCharType(length=128))]
    occurred_at: Annotated[
        datetime,
        UseSqlType(TimestampTzType()),
        UseIndex(name="idx_directory_deletions_occurred_at", columns=["occurred_at"]),
    ]

    c: ClassVar[FieldProxy] = FieldProxy()

    @classmethod
    async def record(
        cls, entity_type: str, entity_id: str
    ) -> "AsyncDirectoryDeletionRow":
        """Append one tombstone for the instant this call is made (UTC)."""
        row = cls(
            entity_type=entity_type,
            entity_id=str(entity_id),
            occurred_at=datetime.now(timezone.utc),
        )
        await row.save()
        return row


__all__ = [
    "INTEGRATION_DOMAIN",
    "DirectoryDeletionRow",
    "AsyncDirectoryDeletionRow",
]
