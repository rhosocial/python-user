# tests/integration/conftest.py
"""Fixtures for the directory integration tables, on a real SQLite schema.

The integration group has no dependency on the identity domain, so its fixtures
build only its own tables through its own migrations -- the same path a
deployment takes.
"""

from pathlib import Path
from typing import Any, AsyncIterator, Iterator, List, Type

import pytest
import pytest_asyncio

from rhosocial.activerecord.backend.impl.sqlite.backend import (
    AsyncSQLiteBackend,
    SQLiteBackend,
)
from rhosocial.activerecord.backend.impl.sqlite.config import SQLiteConnectionConfig
from rhosocial.activerecord.backend.migration import MigrationDirection

from rhosocial.user.models.integration.migrations import (
    run_migrations,
    run_migrations_async,
)
from rhosocial.user.models.integration.projection import (
    AppGroup,
    AppGroupMember,
    AppUser,
    AsyncAppGroup,
    AsyncAppGroupMember,
    AsyncAppUser,
    AsyncDirectoryState,
    DirectoryState,
)
from rhosocial.user.models.integration.tombstones import (
    AsyncDirectoryDeletionRow,
    DirectoryDeletionRow,
)

SYNC_MODELS: List[Type] = [
    DirectoryDeletionRow,
    AppUser,
    AppGroup,
    AppGroupMember,
    DirectoryState,
]
ASYNC_MODELS: List[Type] = [
    AsyncDirectoryDeletionRow,
    AsyncAppUser,
    AsyncAppGroup,
    AsyncAppGroupMember,
    AsyncDirectoryState,
]


def _bind_sync(backend: Any) -> None:
    for model in SYNC_MODELS[1:]:
        model.__backend__ = backend


def _unbind_sync() -> None:
    for model in SYNC_MODELS:
        model.__backend__ = None


def _bind_async(backend: Any) -> None:
    for model in ASYNC_MODELS[1:]:
        model.__backend__ = backend


def _unbind_async() -> None:
    for model in ASYNC_MODELS:
        model.__backend__ = None


@pytest.fixture
def integration_sync_db(tmp_path: Path) -> Iterator[Any]:
    """The integration schema on SQLite, models bound to it (sync)."""
    config = SQLiteConnectionConfig(database=str(tmp_path / "integration.db"))
    DirectoryDeletionRow.configure(config, SQLiteBackend)
    backend = DirectoryDeletionRow.backend()
    _bind_sync(backend)
    run_migrations(backend)
    try:
        yield backend
    finally:
        run_migrations(backend, MigrationDirection.DOWN)
        _unbind_sync()
        backend.disconnect()


@pytest_asyncio.fixture
async def integration_async_db(tmp_path: Path) -> AsyncIterator[Any]:
    """The integration schema on SQLite, models bound to it (async)."""
    config = SQLiteConnectionConfig(database=str(tmp_path / "integration-async.db"))
    await AsyncDirectoryDeletionRow.configure(config, AsyncSQLiteBackend)
    backend = AsyncDirectoryDeletionRow.backend()
    _bind_async(backend)
    await run_migrations_async(backend)
    try:
        yield backend
    finally:
        await run_migrations_async(backend, MigrationDirection.DOWN)
        _unbind_async()
        await backend.disconnect()
