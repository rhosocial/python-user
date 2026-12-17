# apps/user_app/src/rhosocial/user_app/epoch.py
"""One monotonic RBAC epoch shared by every process.

Decision caches can be invalidated locally, but another process cannot observe
that event. A single row holds a version that every mutation bumps; a caller
that wants a shared freshness check can compare the version it cached against
this value. The web application uses no decision cache, so this is primarily a
contract for external consumers and future cross-process caches.
"""

from __future__ import annotations

from typing import Annotated, ClassVar

from rhosocial.activerecord.base import UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.field import DefaultTimestampMixin, IntegerPKMixin
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from rhosocial.user._sources import register_source

EPOCH_ID = 1


@register_source("user_app")
class RbacEpoch(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Singleton row whose ``version`` increments on every RBAC mutation."""

    @classmethod
    def table_name(cls):
        return "app_rbac_epoch"

    @classmethod
    def pk_auto_generated(cls):
        return False

    version: Annotated[int, UseSqlType(IntegerType())] = 0

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncRbacEpoch(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`RbacEpoch`."""

    @classmethod
    def table_name(cls):
        return "app_rbac_epoch"

    @classmethod
    def pk_auto_generated(cls):
        return False

    version: Annotated[int, UseSqlType(IntegerType())] = 0

    c: ClassVar[FieldProxy] = FieldProxy()


def bump_epoch() -> int:
    row = RbacEpoch.find_one(EPOCH_ID)
    if row is None:
        row = RbacEpoch(id=EPOCH_ID, version=1)
    else:
        row.version += 1
    row.save()
    return row.version


async def bump_epoch_async() -> int:
    row = await AsyncRbacEpoch.find_one(EPOCH_ID)
    if row is None:
        row = AsyncRbacEpoch(id=EPOCH_ID, version=1)
    else:
        row.version += 1
    await row.save()
    return row.version


def read_epoch() -> int:
    row = RbacEpoch.find_one(EPOCH_ID)
    return row.version if row is not None else 0


async def read_epoch_async() -> int:
    row = await AsyncRbacEpoch.find_one(EPOCH_ID)
    return row.version if row is not None else 0


__all__ = [
    "EPOCH_ID",
    "RbacEpoch",
    "AsyncRbacEpoch",
    "bump_epoch",
    "bump_epoch_async",
    "read_epoch",
    "read_epoch_async",
]
