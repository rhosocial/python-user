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


class SnapshotHttpClient:
    """Synchronous snapshot reader (``httpx.Client``)."""

    PATH = "/internal/directory/v1/snapshot"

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
        try:
            response = self._client.get(
                self._base_url + self.PATH, params={"since": since}, headers=headers
            )
        except httpx.HTTPError as exc:
            # A dead transport is the same failure as a bad answer: the port
            # promises SnapshotError, never an httpx exception.
            raise SnapshotError(0, f"transport error: {exc}") from exc
        return self.parse(response)

    def close(self) -> None:
        close = getattr(self._client, "close", None)
        if close is not None:
            close()

    @staticmethod
    def parse(response: Any) -> DirectorySnapshot:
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


class AsyncSnapshotHttpClient:
    """Asynchronous counterpart of :class:`SnapshotHttpClient`."""

    PATH = SnapshotHttpClient.PATH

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
        try:
            response = await self._client.get(
                self._base_url + self.PATH, params={"since": since}, headers=headers
            )
        except httpx.HTTPError as exc:
            raise SnapshotError(0, f"transport error: {exc}") from exc
        return SnapshotHttpClient.parse(response)

    async def aclose(self) -> None:
        close = getattr(self._client, "aclose", None)
        if close is not None:
            await close()
