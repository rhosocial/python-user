# tests/integration/test_client.py
"""The snapshot HTTP client: the same contract over both tracks."""

from __future__ import annotations

import httpx
import pytest

from rhosocial.user.integration.client import (
    AsyncSnapshotHttpClient,
    SnapshotError,
    SnapshotHttpClient,
)

PAYLOAD = {
    "version": 42,
    "full": True,
    "users": [
        {
            "user_id": 1,
            "subject": "subject-1",
            "provider": "keycloak",
            "display_name": "Alice",
            "status": "active",
            "roles": ["admin"],
        }
    ],
    "groups": [],
    "memberships": [],
    "permissions": [],
    "deletions": [],
}


def _sync_client(handler) -> SnapshotHttpClient:
    return SnapshotHttpClient(
        base_url="https://console.example",
        token="service-token",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_the_client_parses_a_snapshot_and_sends_the_token() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=PAYLOAD)

    snapshot = _sync_client(handler).snapshot(since=7)

    assert snapshot.version == 42
    assert snapshot.full is True
    assert snapshot.users[0].display_name == "Alice"
    assert seen[0].url.params["since"] == "7"
    assert seen[0].headers["authorization"] == "Bearer service-token"


def test_a_failed_status_is_reported_with_its_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="permission required")

    with pytest.raises(SnapshotError) as raised:
        _sync_client(handler).snapshot()

    assert raised.value.status == 403


def test_a_transport_failure_is_reported_as_a_snapshot_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("control plane unreachable", request=request)

    with pytest.raises(SnapshotError):
        _sync_client(handler).snapshot()


def test_a_body_that_is_not_a_snapshot_is_reported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(SnapshotError):
        _sync_client(handler).snapshot()


async def test_the_async_client_parses_the_same_payload() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=PAYLOAD)

    client = AsyncSnapshotHttpClient(
        base_url="https://console.example",
        token="service-token",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    snapshot = await client.snapshot(since=0)

    assert snapshot.version == 42
    assert snapshot.users[0].subject == "subject-1"
    await client.aclose()
