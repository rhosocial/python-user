# src/rhosocial/user/integration/client.py
"""Read a directory snapshot from the control plane over HTTP.

The client is the narrow end of the contract: it sends the service token and a
cursor, and returns the same frozen value the projector applies. Two tracks, two
classes, no bridge between them.
"""

from __future__ import annotations

from typing import Any

import httpx

from .directory import DirectorySnapshot


class SnapshotError(RuntimeError):
    """The control plane did not answer with a snapshot."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"directory snapshot failed ({status}): {message}")
        self.status = status
        self.message = message


class SnapshotResponse:
    """Track-neutral reading of one snapshot HTTP response.

    It owns the request path and the response -> :class:`DirectorySnapshot`
    projection both clients share; it holds no client and performs no I/O, so
    neither track has to reach into the other for them.
    """

    PATH = "/internal/directory/v1/snapshot"

    @classmethod
    def parse(cls, response: Any) -> DirectorySnapshot:
        """One response as a snapshot, or the error its status deserves."""
        if response.status_code != 200:
            raise SnapshotError(response.status_code, str(response.text)[:240])
        try:
            payload = response.json()
        except ValueError as exc:
            raise SnapshotError(200, f"not JSON: {exc}") from exc
        try:
            return DirectorySnapshot.from_dict(payload)
        except (KeyError, TypeError, ValueError) as exc:
            raise SnapshotError(200, f"not a snapshot: {exc}") from exc


class SnapshotHttpClient:
    """Synchronous snapshot reader (``httpx.Client``)."""

    PATH = SnapshotResponse.PATH

    def __init__(
        self,
        *,
        base_url: str,
        token: str = "",
        timeout: float = 10.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._client = client or httpx.Client(timeout=timeout)

    def snapshot(self, since: int = 0) -> DirectorySnapshot:
        """Ask for the directory, including deletions after *since*."""
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        response = self._client.get(
            self._base_url + self.PATH, params={"since": since}, headers=headers
        )
        return SnapshotResponse.parse(response)

    def close(self) -> None:
        self._client.close()


class AsyncSnapshotHttpClient:
    """Asynchronous counterpart of :class:`SnapshotHttpClient`."""

    PATH = SnapshotResponse.PATH

    def __init__(
        self,
        *,
        base_url: str,
        token: str = "",
        timeout: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def snapshot(self, since: int = 0) -> DirectorySnapshot:
        """Asynchronous counterpart of :meth:`SnapshotHttpClient.snapshot`."""
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        response = await self._client.get(
            self._base_url + self.PATH, params={"since": since}, headers=headers
        )
        return SnapshotResponse.parse(response)

    async def close(self) -> None:
        """Close the underlying ``httpx.AsyncClient`` (async twin of ``close``)."""
        await self._client.aclose()
