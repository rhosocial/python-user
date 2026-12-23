# src/rhosocial/user/integration/__init__.py
"""Directory integration: the snapshot contract, tombstones and a projection.

Three pieces, usable independently:

- :mod:`~rhosocial.user.integration.directory` -- frozen dataclasses and the
  ``DirectorySource`` protocol. Pure data, no storage, no backend.
- :mod:`~rhosocial.user.integration.tombstones` -- ``directory_deletions``, the
  append-only record of removed users, groups and memberships.
- :mod:`~rhosocial.user.integration.projection` -- ``app_*`` tables plus
  ``DirectoryProjector`` / ``AsyncDirectoryProjector``: apply a snapshot, keep
  the version.

Importing the package registers the integration tables with
``rhosocial.user.schema``, so ``create_all`` covers them. Versioned
deployments use :mod:`rhosocial.user.integration.migrations` instead.
"""

from .client import (
    AsyncSnapshotHttpClient,
    SnapshotError,
    SnapshotHttpClient,
    SnapshotResponse,
)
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
    PermissionCatalogEntry,
)
from .projection import (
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
from .tombstones import AsyncDirectoryDeletionRow, DirectoryDeletionRow

__all__ = [
    "ENTITY_GROUP",
    "ENTITY_MEMBERSHIP",
    "ENTITY_USER",
    "DirectoryDeletion",
    "DirectoryGroup",
    "DirectoryMembership",
    "DirectorySnapshot",
    "DirectorySource",
    "DirectoryUser",
    "PermissionCatalogEntry",
    "AppGroup",
    "AppGroupMember",
    "AppUser",
    "AsyncAppGroup",
    "AsyncAppGroupMember",
    "AsyncAppUser",
    "AsyncDirectoryProjector",
    "AsyncDirectoryState",
    "DirectoryProjector",
    "DirectoryState",
    "AsyncDirectoryDeletionRow",
    "DirectoryDeletionRow",
    "SnapshotError",
    "SnapshotHttpClient",
    "SnapshotResponse",
    "AsyncSnapshotHttpClient",
]
