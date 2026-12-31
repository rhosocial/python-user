# src/rhosocial/user/integration/__init__.py
"""Directory integration: the snapshot contract and the HTTP client.

Two pieces, usable independently:

- :mod:`~rhosocial.user.integration.directory` -- frozen dataclasses and the
  ``DirectorySource`` protocol. Pure data, no storage, no backend.
- :mod:`~rhosocial.user.integration.client` -- ``SnapshotHttpClient`` /
  ``AsyncSnapshotHttpClient``, reading a snapshot from the control plane.

The tables this domain owns moved to the ActiveRecord side with the family
convention: ``directory_deletions`` is
:mod:`rhosocial.user.models.integration.tombstones`, the ``app_*`` projection
tables and the projectors are
:mod:`rhosocial.user.models.integration.projection`, and the ordered versions
are :mod:`rhosocial.user.models.integration.migrations` — importing that module
registers the tables with ``rhosocial.user.models.impl.postgres.schema``, so
``create_all`` covers them.  This package stays free of ORM imports, so a
consumer that only reads a snapshot never imports a model.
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
    "SnapshotError",
    "SnapshotHttpClient",
    "SnapshotResponse",
    "AsyncSnapshotHttpClient",
]
