# tests/integration/test_directory.py
"""The snapshot contract, the tombstones, and the migrations that create them."""

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from rhosocial.user.integration.directory import (
    DirectoryDeletion,
    DirectoryGroup,
    DirectoryMembership,
    DirectorySnapshot,
    DirectoryUser,
    PermissionCatalogEntry,
)
from rhosocial.user.models.integration.migrations import (
    create_directory_deletions,
    create_directory_projection_tables,
)
from rhosocial.user.models.integration.tombstones import (
    AsyncDirectoryDeletionRow,
    DirectoryDeletionRow,
)

EXPECTED_TABLES = (
    "directory_deletions",
    "app_users",
    "app_groups",
    "app_group_members",
    "directory_state",
)


def _as_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _table_exists(backend: Any, name: str) -> bool:
    introspector = backend.introspector
    return any(
        introspector.table_exists(candidate)
        for candidate in (name, name.upper(), name.lower())
    )


def test_a_snapshot_survives_a_json_round_trip() -> None:
    snapshot = DirectorySnapshot(
        version=1_700_000_000_000_000,
        full=True,
        users=(
            DirectoryUser(1, "subject-1", "keycloak", "Alice", "active", ("admin",)),
            DirectoryUser(2, "", "", "", "active"),
        ),
        groups=(
            DirectoryGroup(10, "platform", None, ("admin",)),
            DirectoryGroup(11, "ops", 10),
        ),
        memberships=(DirectoryMembership(10, 1),),
        permissions=(
            PermissionCatalogEntry("user.users:read", "user.users", "read", "allow"),
        ),
        deletions=(
            DirectoryDeletion("membership", "10:2", "2026-12-18T09:00:00+00:00"),
        ),
    )

    restored = DirectorySnapshot.from_dict(json.loads(json.dumps(snapshot.to_dict())))

    assert restored == snapshot
    assert restored.to_dict() == snapshot.to_dict()
    assert restored.users[1].roles == ()
    assert restored.groups[1].parent_id == 10
    assert restored.deletions[0].entity_id == "10:2"


def test_an_incremental_snapshot_round_trips_as_incremental() -> None:
    snapshot = DirectorySnapshot(version=7, full=False)

    restored = DirectorySnapshot.from_dict(json.loads(json.dumps(snapshot.to_dict())))

    assert restored == snapshot
    assert restored.full is False
    assert restored.users == ()


def test_the_integration_migrations_create_their_tables(
    integration_sync_db: Any,
) -> None:
    for name in EXPECTED_TABLES:
        assert _table_exists(integration_sync_db, name), name


def test_the_projection_migration_depends_on_the_tombstones() -> None:
    assert (
        create_directory_deletions.__migration__.version == "v010_directory_deletions"
    )
    assert create_directory_projection_tables.__migration__.dependencies == (
        "v010_directory_deletions",
    )


def test_a_tombstone_is_recorded_with_the_current_instant(
    integration_sync_db: Any,
) -> None:
    row = DirectoryDeletionRow.record("user", 42)

    stored = DirectoryDeletionRow.query().all()
    assert len(stored) == 1
    assert stored[0].id == row.id
    assert stored[0].entity_type == "user"
    assert stored[0].entity_id == "42"
    occurred = _as_datetime(stored[0].occurred_at)
    assert occurred.tzinfo is not None
    assert abs(
        datetime.now(timezone.utc) - occurred.astimezone(timezone.utc)
    ) < timedelta(minutes=5)


async def test_the_async_tombstone_records_and_reads_back(
    integration_async_db: Any,
) -> None:
    await AsyncDirectoryDeletionRow.record("membership", "10:1")

    stored = await AsyncDirectoryDeletionRow.query().all()
    assert len(stored) == 1
    assert (stored[0].entity_type, stored[0].entity_id) == ("membership", "10:1")
    assert _as_datetime(stored[0].occurred_at).tzinfo is not None
