# tests/integration/test_directory_source_contract.py
"""The ``DirectorySource`` port contract, run against every implementation.

One suite, two sources: the in-memory fake and the real HTTP client over
``httpx.MockTransport``. No network, no database -- the port is the only thing
under test, so an assertion that passes for one implementation must pass for
the other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import AsyncIterator, Callable

import httpx
import pytest
import pytest_asyncio
from directory_fakes import FakeDirectory, FakeDirectorySource, instant

from rhosocial.user.integration.client import (
    AsyncSnapshotHttpClient,
    SnapshotError,
)
from rhosocial.user.integration.directory import (
    DirectoryDeletion,
    DirectoryGroup,
    DirectoryMembership,
    DirectorySnapshot,
    DirectorySource,
    DirectoryUser,
    PermissionCatalogEntry,
)

FIRST_DELETION_AT = 1_700_000_000_000_000
SECOND_DELETION_AT = 1_700_000_000_100_000
VERSION = 1_700_000_000_500_000

USERS = (DirectoryUser(2, "subject-2", "keycloak", "Bob", "active"),)
GROUPS = (
    DirectoryGroup(10, "platform", None, ("admin",)),
    DirectoryGroup(11, "ops", 10),
)
MEMBERSHIPS = (DirectoryMembership(10, 1),)
PERMISSIONS = (
    PermissionCatalogEntry("user.users:read", "user.users", "read", "allow"),
)
DELETIONS = (
    (
        FIRST_DELETION_AT,
        DirectoryDeletion("membership", "10:2", instant(FIRST_DELETION_AT)),
    ),
    (
        SECOND_DELETION_AT,
        DirectoryDeletion("user", "1", instant(SECOND_DELETION_AT)),
    ),
)


def _directory() -> FakeDirectory:
    """The one deterministic directory both implementations serve."""
    return FakeDirectory(
        version=VERSION,
        users=USERS,
        groups=GROUPS,
        memberships=MEMBERSHIPS,
        permissions=PERMISSIONS,
        deletions=DELETIONS,
    )


class _HttpDirectoryServer:
    """A ``MockTransport`` handler serving a directory like the control plane.

    Records the ``since`` it was asked for and can be switched into a
    transport failure or a malformed body, mirroring the fake's switches.
    """

    def __init__(self, directory: FakeDirectory) -> None:
        self.directory = directory
        self.requested: list[int] = []
        self.transport_failure = False
        self.malformed = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        since = int(request.url.params["since"])
        self.requested.append(since)
        if self.transport_failure:
            raise httpx.ConnectError("control plane unreachable", request=request)
        if self.malformed:
            return httpx.Response(200, json={"unexpected": True})
        return httpx.Response(200, json=self.directory.snapshot(since).to_dict())


@dataclass
class _Harness:
    """One implementation of the port plus the knobs this suite drives."""

    source: DirectorySource
    requested: list[int]
    fail_transport: Callable[[], None]
    send_malformed: Callable[[], None]


@pytest_asyncio.fixture(params=["fake", "http"])
async def harness(request: pytest.FixtureRequest) -> AsyncIterator[_Harness]:
    """The fake and the real client, behind the identical port contract."""
    directory = _directory()
    if request.param == "fake":
        fake = FakeDirectorySource(directory)
        yield _Harness(
            source=fake,
            requested=fake.requested,
            fail_transport=lambda: setattr(fake, "outage", True),
            send_malformed=lambda: setattr(fake, "malformed", True),
        )
        return

    server = _HttpDirectoryServer(directory)
    client = AsyncSnapshotHttpClient(
        base_url="https://console.example",
        token="service-token",
        client=httpx.AsyncClient(transport=httpx.MockTransport(server.handle)),
    )
    try:
        yield _Harness(
            source=client,
            requested=server.requested,
            fail_transport=lambda: setattr(server, "transport_failure", True),
            send_malformed=lambda: setattr(server, "malformed", True),
        )
    finally:
        await client.aclose()


async def test_snapshot_returns_only_contract_types(harness: _Harness) -> None:
    snapshot = await harness.source.snapshot()

    # Exact types, not subclasses: nothing an implementation owns may cross
    # the port -- only the frozen DTOs from rhosocial.user.integration.directory.
    assert type(snapshot) is DirectorySnapshot
    assert type(snapshot.version) is int
    assert type(snapshot.full) is bool
    assert type(snapshot.users) is tuple
    assert type(snapshot.groups) is tuple
    assert type(snapshot.memberships) is tuple
    assert type(snapshot.permissions) is tuple
    assert type(snapshot.deletions) is tuple
    assert all(type(user) is DirectoryUser for user in snapshot.users)
    assert all(type(group) is DirectoryGroup for group in snapshot.groups)
    assert all(type(item) is DirectoryMembership for item in snapshot.memberships)
    assert all(type(entry) is PermissionCatalogEntry for entry in snapshot.permissions)
    assert all(type(deletion) is DirectoryDeletion for deletion in snapshot.deletions)


async def test_the_answer_is_deterministic(harness: _Harness) -> None:
    first = await harness.source.snapshot()
    second = await harness.source.snapshot()

    assert first == second
    assert first.to_dict() == second.to_dict()


async def test_a_full_request_returns_the_whole_directory(harness: _Harness) -> None:
    snapshot = await harness.source.snapshot()

    assert snapshot.full is True
    assert snapshot.version == VERSION
    assert snapshot.users == USERS
    assert snapshot.groups == GROUPS
    assert snapshot.memberships == MEMBERSHIPS
    assert snapshot.permissions == PERMISSIONS
    assert snapshot.deletions == tuple(deletion for _, deletion in DELETIONS)
    assert harness.requested == [0]


async def test_since_narrows_only_the_tombstones(harness: _Harness) -> None:
    full = await harness.source.snapshot()
    incremental = await harness.source.snapshot(FIRST_DELETION_AT)

    assert incremental.full is False
    assert incremental.version == full.version
    # Rows are the current state and are sent whole; only deletions are a log.
    assert incremental.users == full.users
    assert incremental.groups == full.groups
    assert incremental.memberships == full.memberships
    assert incremental.permissions == full.permissions
    assert incremental.deletions == (DELETIONS[1][1],)
    assert harness.requested == [0, FIRST_DELETION_AT]


async def test_the_cursor_at_the_source_version_returns_no_tombstones(
    harness: _Harness,
) -> None:
    snapshot = await harness.source.snapshot(VERSION)

    assert snapshot.full is False
    assert snapshot.users == USERS
    assert snapshot.deletions == ()
    assert harness.requested == [VERSION]


async def test_a_transport_failure_surfaces_as_a_snapshot_error(
    harness: _Harness,
) -> None:
    harness.fail_transport()

    # Nothing from the transport layer (httpx or otherwise) may leak through.
    with pytest.raises(SnapshotError):
        await harness.source.snapshot()


async def test_a_malformed_answer_surfaces_as_a_snapshot_error(
    harness: _Harness,
) -> None:
    harness.send_malformed()

    with pytest.raises(SnapshotError):
        await harness.source.snapshot()
