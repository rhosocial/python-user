# tests/integration/directory_fakes.py
"""Test doubles for the ``DirectorySource`` port.

:class:`FakeDirectory` is the deterministic directory a fake control plane
serves; its ``since`` cursor narrows exactly the tombstone list, as the
contract describes. :class:`FakeDirectorySource` wraps it in the port and can
be switched into a transport outage or a malformed answer, so one contract
suite can drive it and the real HTTP client through identical assertions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Tuple

from rhosocial.user.integration.client import SnapshotError
from rhosocial.user.integration.directory import (
    DirectoryDeletion,
    DirectoryGroup,
    DirectoryMembership,
    DirectorySnapshot,
    DirectoryUser,
    PermissionCatalogEntry,
)

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def instant(microseconds: int) -> str:
    """An epoch-microsecond instant as the ISO-8601 string the DTO carries."""
    return (_EPOCH + timedelta(microseconds=microseconds)).isoformat()


@dataclass(frozen=True)
class FakeDirectory:
    """The directory a fake control plane serves.

    ``deletions`` pairs each tombstone with its epoch-microsecond instant --
    the same value the DTO carries as ``occurred_at``, kept numeric so
    ``since`` can filter it without parsing timestamps back.
    """

    version: int = 0
    users: Tuple[DirectoryUser, ...] = ()
    groups: Tuple[DirectoryGroup, ...] = ()
    memberships: Tuple[DirectoryMembership, ...] = ()
    permissions: Tuple[PermissionCatalogEntry, ...] = ()
    deletions: Tuple[Tuple[int, DirectoryDeletion], ...] = ()

    def snapshot(self, since: int = 0) -> DirectorySnapshot:
        """The directory, with only the tombstones recorded after *since*."""
        return DirectorySnapshot(
            version=self.version,
            full=since == 0,
            users=self.users,
            groups=self.groups,
            memberships=self.memberships,
            permissions=self.permissions,
            deletions=tuple(deletion for at, deletion in self.deletions if at > since),
        )


class FakeDirectorySource:
    """An in-memory ``DirectorySource`` with scripted failures.

    ``outage`` makes ``snapshot`` fail the way an unreachable control plane
    does; ``malformed`` makes it fail the way an unparseable payload does.
    Both surface as the contract's ``SnapshotError``, never as the fake's own
    exception type. ``requested`` records every cursor it was asked for.
    """

    def __init__(self, directory: FakeDirectory | None = None) -> None:
        self.directory = directory if directory is not None else FakeDirectory()
        self.requested: list[int] = []
        self.outage = False
        self.malformed = False

    async def snapshot(self, since: int = 0) -> DirectorySnapshot:
        """Serve the directory, or the failure currently scripted."""
        self.requested.append(since)
        if self.outage:
            raise SnapshotError(503, "control plane unavailable")
        if self.malformed:
            raise SnapshotError(200, "not a snapshot: malformed payload")
        return self.directory.snapshot(since)


__all__ = ["FakeDirectory", "FakeDirectorySource", "instant"]
