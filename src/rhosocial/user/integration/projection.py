# src/rhosocial/user/integration/projection.py
"""An application's own copy of the directory, built from snapshots.

The control plane owns the organisation; an application that needs to answer
"who is this and what may they do" keeps a local, read-only projection instead
of calling the control plane on the request path. This module is that
projection: four tables, the ids they receive from the source, and the projector
that applies one :class:`~rhosocial.user.integration.directory.DirectorySnapshot`
to them.

The projector is protocol-only. It never learns how the snapshot was obtained:
:meth:`AsyncDirectoryProjector.pull` takes any object with an ``async def
snapshot(since)`` (an HTTP adapter over ``httpx`` is a few lines and belongs to
the application), and :meth:`AsyncDirectoryProjector.sync` takes the value
itself.

Applying a snapshot is idempotent: rows are matched by their source id and
written only when a value actually differs, and the deletion tombstones are
"remove if present". Applying the same snapshot twice therefore leaves the same
rows and the same version.

The tables carry no foreign keys between them. Each id is the source's, and a
projection is a copy of someone else's facts, not a schema this application
owns the referential integrity of.
"""

from __future__ import annotations

from typing import Any, ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.backend.expression.types import BigIntType, VarCharType
from rhosocial.activerecord.base import UseSqlType
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import (
    CompositePKMixin,
    DefaultTimestampMixin,
)
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

from .._sources import register_source
from .directory import (
    ENTITY_GROUP,
    ENTITY_MEMBERSHIP,
    ENTITY_USER,
    DirectoryDeletion,
    DirectoryGroup,
    DirectoryMembership,
    DirectorySnapshot,
    DirectorySource,
    DirectoryUser,
)
from .tombstones import INTEGRATION_DOMAIN

# =========================================================================
# Projection tables
# =========================================================================


@register_source(INTEGRATION_DOMAIN)
class AppUser(DefaultTimestampMixin, ActiveRecord):
    """One account as this application sees it; the source's id is the key."""

    @classmethod
    def table_name(cls):
        return "app_users"

    @classmethod
    def primary_key(cls):
        return "user_id"

    user_id: Annotated[int, UseSqlType(BigIntType())]
    name: Annotated[str, UseSqlType(VarCharType(length=255))] = ""
    status: Annotated[str, UseSqlType(VarCharType(length=32))] = "active"

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncAppUser(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`AppUser`."""

    @classmethod
    def table_name(cls):
        return "app_users"

    @classmethod
    def primary_key(cls):
        return "user_id"

    user_id: Annotated[int, UseSqlType(BigIntType())]
    name: Annotated[str, UseSqlType(VarCharType(length=255))] = ""
    status: Annotated[str, UseSqlType(VarCharType(length=32))] = "active"

    c: ClassVar[FieldProxy] = FieldProxy()


@register_source(INTEGRATION_DOMAIN)
class AppGroup(DefaultTimestampMixin, ActiveRecord):
    """One group; ``parent_id`` keeps the source's hierarchy."""

    @classmethod
    def table_name(cls):
        return "app_groups"

    @classmethod
    def primary_key(cls):
        return "group_id"

    group_id: Annotated[int, UseSqlType(BigIntType())]
    name: Annotated[str, UseSqlType(VarCharType(length=128))] = ""
    parent_id: Annotated[Optional[int], UseSqlType(BigIntType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncAppGroup(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`AppGroup`."""

    @classmethod
    def table_name(cls):
        return "app_groups"

    @classmethod
    def primary_key(cls):
        return "group_id"

    group_id: Annotated[int, UseSqlType(BigIntType())]
    name: Annotated[str, UseSqlType(VarCharType(length=128))] = ""
    parent_id: Annotated[Optional[int], UseSqlType(BigIntType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()


@register_source(INTEGRATION_DOMAIN)
class AppGroupMember(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """One membership row (composite PK group_id+user_id)."""

    @classmethod
    def table_name(cls):
        return "app_group_members"

    @classmethod
    def primary_key(cls):
        return ("group_id", "user_id")

    group_id: Annotated[int, UseSqlType(BigIntType())]
    user_id: Annotated[int, UseSqlType(BigIntType())]

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncAppGroupMember(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`AppGroupMember`."""

    @classmethod
    def table_name(cls):
        return "app_group_members"

    @classmethod
    def primary_key(cls):
        return ("group_id", "user_id")

    group_id: Annotated[int, UseSqlType(BigIntType())]
    user_id: Annotated[int, UseSqlType(BigIntType())]

    c: ClassVar[FieldProxy] = FieldProxy()


@register_source(INTEGRATION_DOMAIN)
class DirectoryState(DefaultTimestampMixin, ActiveRecord):
    """The version of the snapshot last applied; exactly one row, ``id=1``."""

    @classmethod
    def table_name(cls):
        return "directory_state"

    @classmethod
    def primary_key(cls):
        return "id"

    id: Annotated[int, UseSqlType(BigIntType())]
    version: Annotated[int, UseSqlType(BigIntType())] = 0

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncDirectoryState(DefaultTimestampMixin, AsyncActiveRecord):
    """Async twin of :class:`DirectoryState`."""

    @classmethod
    def table_name(cls):
        return "directory_state"

    @classmethod
    def primary_key(cls):
        return "id"

    id: Annotated[int, UseSqlType(BigIntType())]
    version: Annotated[int, UseSqlType(BigIntType())] = 0

    c: ClassVar[FieldProxy] = FieldProxy()


# =========================================================================
# Projectors
# =========================================================================


class DirectoryProjector:
    """Apply snapshots to the projection tables (synchronous track).

    Bind the four models to the application's backend before calling; the
    projector holds no backend of its own so one process may project several
    directories onto several backends.
    """

    #: The one row of ``directory_state``.
    STATE_ID = 1

    def sync(self, snapshot: DirectorySnapshot) -> None:
        """Apply *snapshot*: upsert what it lists, remove what it tombstones."""
        with AppUser.backend().transaction():
            for user in snapshot.users:
                self._apply_user(user)
            for group in snapshot.groups:
                self._apply_group(group)
            for membership in snapshot.memberships:
                self._apply_membership(membership)
            for deletion in snapshot.deletions:
                self._apply_deletion(deletion)
            self._store_version(snapshot.version)

    def pull(self, client: Any, since: int = 0) -> DirectorySnapshot:
        """Ask *client* for a snapshot and apply it; return what was applied.

        *client* is any object with a synchronous ``snapshot(since)``. The
        async twin takes the async one; the two tracks are never mixed.
        """
        snapshot = client.snapshot(since)
        self.sync(snapshot)
        return snapshot

    @staticmethod
    def membership_key(group_id: int, user_id: int) -> str:
        """The tombstone ``entity_id`` that names one membership."""
        return f"{group_id}:{user_id}"

    @staticmethod
    def membership_ids(entity_id: str) -> tuple[int, int]:
        """The ``(group_id, user_id)`` a membership tombstone names."""
        group, _, user = entity_id.partition(":")
        return int(group), int(user)

    # --- internals ---------------------------------------------------------

    def _apply_user(self, user: DirectoryUser) -> None:
        row = AppUser.find_one(user.user_id)
        if row is None:
            AppUser(
                user_id=user.user_id, name=user.display_name, status=user.status
            ).save()
            return
        if row.name != user.display_name or row.status != user.status:
            row.name = user.display_name
            row.status = user.status
            row.save()

    def _apply_group(self, group: DirectoryGroup) -> None:
        row = AppGroup.find_one(group.group_id)
        if row is None:
            AppGroup(
                group_id=group.group_id, name=group.name, parent_id=group.parent_id
            ).save()
            return
        if row.name != group.name or row.parent_id != group.parent_id:
            row.name = group.name
            row.parent_id = group.parent_id
            row.save()

    def _apply_membership(self, membership: DirectoryMembership) -> None:
        held = AppGroupMember.find_one((membership.group_id, membership.user_id))
        if held is None:
            AppGroupMember(
                group_id=membership.group_id, user_id=membership.user_id
            ).save()

    def _apply_deletion(self, deletion: DirectoryDeletion) -> None:
        if deletion.entity_type == ENTITY_USER:
            self._delete_user(int(deletion.entity_id))
        elif deletion.entity_type == ENTITY_GROUP:
            self._delete_group(int(deletion.entity_id))
        elif deletion.entity_type == ENTITY_MEMBERSHIP:
            self._delete_membership(*self.membership_ids(deletion.entity_id))
        # An entity type this projection does not mirror is not an error: the
        # source may grow one before the client does.

    def _delete_user(self, user_id: int) -> None:
        row = AppUser.find_one(user_id)
        if row is not None:
            row.delete()
        (AppGroupMember.query().where(AppGroupMember.c.user_id == user_id).delete_all())

    def _delete_group(self, group_id: int) -> None:
        row = AppGroup.find_one(group_id)
        if row is not None:
            row.delete()
        (
            AppGroupMember.query()
            .where(AppGroupMember.c.group_id == group_id)
            .delete_all()
        )

    def _delete_membership(self, group_id: int, user_id: int) -> None:
        row = AppGroupMember.find_one((group_id, user_id))
        if row is not None:
            row.delete()

    def _store_version(self, version: int) -> None:
        state = DirectoryState.find_one(self.STATE_ID)
        if state is None:
            DirectoryState(id=self.STATE_ID, version=version).save()
        elif state.version != version:
            state.version = version
            state.save()


class AsyncDirectoryProjector:
    """Asynchronous counterpart of :class:`DirectoryProjector`."""

    #: The one row of ``directory_state``.
    STATE_ID = 1

    async def sync(self, snapshot: DirectorySnapshot) -> None:
        """Apply *snapshot*: upsert what it lists, remove what it tombstones."""
        async with AsyncAppUser.backend().transaction():
            for user in snapshot.users:
                await self._apply_user(user)
            for group in snapshot.groups:
                await self._apply_group(group)
            for membership in snapshot.memberships:
                await self._apply_membership(membership)
            for deletion in snapshot.deletions:
                await self._apply_deletion(deletion)
            await self._store_version(snapshot.version)

    async def pull(self, client: DirectorySource, since: int = 0) -> DirectorySnapshot:
        """Ask *client* for a snapshot and apply it; return what was applied.

        *client* is any object with an ``async def snapshot(since)`` -- the
        :class:`~rhosocial.user.integration.directory.DirectorySource` shape.
        """
        snapshot = await client.snapshot(since)
        await self.sync(snapshot)
        return snapshot

    @staticmethod
    def membership_key(group_id: int, user_id: int) -> str:
        """The tombstone ``entity_id`` that names one membership."""
        return f"{group_id}:{user_id}"

    @staticmethod
    def membership_ids(entity_id: str) -> tuple[int, int]:
        """The ``(group_id, user_id)`` a membership tombstone names."""
        group, _, user = entity_id.partition(":")
        return int(group), int(user)

    # --- internals ---------------------------------------------------------

    async def _apply_user(self, user: DirectoryUser) -> None:
        row = await AsyncAppUser.find_one(user.user_id)
        if row is None:
            await AsyncAppUser(
                user_id=user.user_id, name=user.display_name, status=user.status
            ).save()
            return
        if row.name != user.display_name or row.status != user.status:
            row.name = user.display_name
            row.status = user.status
            await row.save()

    async def _apply_group(self, group: DirectoryGroup) -> None:
        row = await AsyncAppGroup.find_one(group.group_id)
        if row is None:
            await AsyncAppGroup(
                group_id=group.group_id, name=group.name, parent_id=group.parent_id
            ).save()
            return
        if row.name != group.name or row.parent_id != group.parent_id:
            row.name = group.name
            row.parent_id = group.parent_id
            await row.save()

    async def _apply_membership(self, membership: DirectoryMembership) -> None:
        held = await AsyncAppGroupMember.find_one(
            (membership.group_id, membership.user_id)
        )
        if held is None:
            await AsyncAppGroupMember(
                group_id=membership.group_id, user_id=membership.user_id
            ).save()

    async def _apply_deletion(self, deletion: DirectoryDeletion) -> None:
        if deletion.entity_type == ENTITY_USER:
            await self._delete_user(int(deletion.entity_id))
        elif deletion.entity_type == ENTITY_GROUP:
            await self._delete_group(int(deletion.entity_id))
        elif deletion.entity_type == ENTITY_MEMBERSHIP:
            await self._delete_membership(*self.membership_ids(deletion.entity_id))

    async def _delete_user(self, user_id: int) -> None:
        row = await AsyncAppUser.find_one(user_id)
        if row is not None:
            await row.delete()
        await (
            AsyncAppGroupMember.query()
            .where(AsyncAppGroupMember.c.user_id == user_id)
            .delete_all()
        )

    async def _delete_group(self, group_id: int) -> None:
        row = await AsyncAppGroup.find_one(group_id)
        if row is not None:
            await row.delete()
        await (
            AsyncAppGroupMember.query()
            .where(AsyncAppGroupMember.c.group_id == group_id)
            .delete_all()
        )

    async def _delete_membership(self, group_id: int, user_id: int) -> None:
        row = await AsyncAppGroupMember.find_one((group_id, user_id))
        if row is not None:
            await row.delete()

    async def _store_version(self, version: int) -> None:
        state = await AsyncDirectoryState.find_one(self.STATE_ID)
        if state is None:
            await AsyncDirectoryState(id=self.STATE_ID, version=version).save()
        elif state.version != version:
            state.version = version
            await state.save()


__all__ = [
    "AppUser",
    "AsyncAppUser",
    "AppGroup",
    "AsyncAppGroup",
    "AppGroupMember",
    "AsyncAppGroupMember",
    "DirectoryState",
    "AsyncDirectoryState",
    "DirectoryProjector",
    "AsyncDirectoryProjector",
]
