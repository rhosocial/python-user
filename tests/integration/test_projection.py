# tests/integration/test_projection.py
"""Applying directory snapshots to the local projection tables."""

import pytest

from typing import Any

from rhosocial.user.integration.directory import (
    ENTITY_GROUP,
    ENTITY_MEMBERSHIP,
    ENTITY_USER,
    DirectoryDeletion,
    DirectoryGroup,
    DirectoryMembership,
    DirectorySnapshot,
    DirectoryUser,
    PermissionCatalogEntry,
)
from rhosocial.user.models.integration.projection import (
    AppGroup,
    AppGroupMember,
    AppUser,
    AsyncAppGroup,
    AsyncAppGroupMember,
    AsyncAppUser,
    AsyncDirectoryProjector,
    AsyncDirectoryState,
    DirectoryProjector,
    DirectoryState,
)

VERSION = 1_700_000_000_000_000
NEXT_VERSION = VERSION + 1_000_000


def _full_snapshot(version: int = VERSION) -> DirectorySnapshot:
    return DirectorySnapshot(
        version=version,
        full=True,
        users=(
            DirectoryUser(1, "subject-1", "keycloak", "Alice", "active", ("admin",)),
            DirectoryUser(2, "subject-2", "keycloak", "Bob", "active"),
        ),
        groups=(DirectoryGroup(10, "platform", None, ("admin",)),),
        memberships=(DirectoryMembership(10, 1), DirectoryMembership(10, 2)),
        permissions=(
            PermissionCatalogEntry("user.users:read", "user.users", "read", "allow"),
        ),
    )


def _incremental_snapshot() -> DirectorySnapshot:
    return DirectorySnapshot(
        version=NEXT_VERSION,
        full=False,
        deletions=(
            DirectoryDeletion(ENTITY_MEMBERSHIP, "10:2", "2026-12-18T09:00:00+00:00"),
            DirectoryDeletion(ENTITY_USER, "1", "2026-12-18T09:00:01+00:00"),
        ),
    )


class _FailingSource:
    """A control plane that is down: every pull raises."""

    async def snapshot(self, since: int = 0) -> DirectorySnapshot:
        raise RuntimeError("control plane unavailable")


class _Source:
    """A control plane stand-in: answers one fixed snapshot and records ``since``."""

    def __init__(self) -> None:
        self.requested: list[int] = []

    async def snapshot(self, since: int = 0) -> DirectorySnapshot:
        self.requested.append(since)
        return _full_snapshot(version=NEXT_VERSION)


async def test_a_full_snapshot_builds_every_projection_table(
    integration_async_db: Any,
) -> None:
    await AsyncDirectoryProjector().sync(_full_snapshot())

    users = {row.user_id: row for row in await AsyncAppUser.query().all()}
    assert sorted(users) == [1, 2]
    assert (users[1].name, users[1].status) == ("Alice", "active")
    assert users[2].name == "Bob"

    groups = await AsyncAppGroup.query().all()
    assert [(row.group_id, row.name, row.parent_id) for row in groups] == [
        (10, "platform", None)
    ]

    members = await AsyncAppGroupMember.query().all()
    assert sorted((row.group_id, row.user_id) for row in members) == [(10, 1), (10, 2)]

    state = await AsyncDirectoryState.find_one(1)
    assert state is not None
    assert state.version == VERSION


async def test_an_incremental_snapshot_applies_its_deletions(
    integration_async_db: Any,
) -> None:
    projector = AsyncDirectoryProjector()
    await projector.sync(_full_snapshot())

    await projector.sync(_incremental_snapshot())

    assert [row.user_id for row in await AsyncAppUser.query().all()] == [2]
    # The membership tombstone removed 10:2; 10:1 went with its user.
    assert await AsyncAppGroupMember.query().count() == 0
    assert await AsyncAppGroup.query().count() == 1
    state = await AsyncDirectoryState.find_one(1)
    assert state.version == NEXT_VERSION


async def test_applying_the_same_snapshot_twice_changes_nothing(
    integration_async_db: Any,
) -> None:
    projector = AsyncDirectoryProjector()
    snapshot = _full_snapshot()

    await projector.sync(snapshot)
    before = (
        await AsyncAppUser.query().count(),
        await AsyncAppGroup.query().count(),
        await AsyncAppGroupMember.query().count(),
        (await AsyncDirectoryState.find_one(1)).version,
    )

    await projector.sync(snapshot)
    after = (
        await AsyncAppUser.query().count(),
        await AsyncAppGroup.query().count(),
        await AsyncAppGroupMember.query().count(),
        (await AsyncDirectoryState.find_one(1)).version,
    )

    assert after == before
    assert before == (2, 1, 2, VERSION)


async def test_pull_asks_the_client_for_the_version_it_was_given(
    integration_async_db: Any,
) -> None:
    source = _Source()

    applied = await AsyncDirectoryProjector().pull(source, since=VERSION)

    assert source.requested == [VERSION]
    assert applied.full is True
    assert await AsyncAppUser.query().count() == 2
    state = await AsyncDirectoryState.find_one(1)
    assert state.version == NEXT_VERSION


def test_the_sync_projector_applies_the_same_contract(
    integration_sync_db: Any,
) -> None:
    projector = DirectoryProjector()

    projector.sync(_full_snapshot())
    assert AppUser.query().count() == 2
    assert AppGroupMember.query().count() == 2
    assert DirectoryState.find_one(1).version == VERSION

    projector.sync(
        DirectorySnapshot(
            version=NEXT_VERSION,
            full=False,
            deletions=(
                DirectoryDeletion(ENTITY_GROUP, "10", "2026-12-18T09:00:00+00:00"),
            ),
        )
    )
    assert AppGroup.query().count() == 0
    assert AppGroupMember.query().count() == 0
    assert DirectoryState.find_one(1).version == NEXT_VERSION


def test_the_sync_projector_is_idempotent(integration_sync_db: Any) -> None:
    projector = DirectoryProjector()
    snapshot = _full_snapshot()

    projector.sync(snapshot)
    projector.sync(snapshot)

    assert AppUser.query().count() == 2
    assert AppGroupMember.query().count() == 2
    assert DirectoryState.find_one(1).version == VERSION


async def test_a_failed_pull_keeps_the_last_good_projection(
    integration_async_db: Any,
) -> None:
    projector = AsyncDirectoryProjector()
    await projector.sync(_full_snapshot())

    with pytest.raises(RuntimeError):
        await projector.pull(_FailingSource(), since=VERSION)

    assert await AsyncAppUser.query().count() == 2
    assert (await AsyncDirectoryState.find_one(1)).version == VERSION
