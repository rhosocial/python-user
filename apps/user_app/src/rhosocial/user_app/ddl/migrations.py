# apps/user_app/src/rhosocial/user_app/ddl/migrations.py
"""The application tables as named migrations, applied by the backend CLI.

The framework owns the identity, RBAC and audit tables
(:mod:`rhosocial.user.models.impl.postgres.migration`); this module adds the tables the
application attaches to the identity anchor.  Both are named migrations whose
steps are the named queries of :mod:`rhosocial.user.models.impl.postgres.schema`, so the schema
has one definition and the backend CLI applies it.

``user_infos`` is the framework's optional profile module and is created with
the identity group, not here.

Apply the framework group first, then this one (the application tables point at
``users``)::

    python -m rhosocial.activerecord.backend.impl.postgres named-migration \\
        rhosocial.user.models.impl.postgres.migration --all \\
        --named-connection connections.production \\
        --record-store user-migrations.json

    python -m rhosocial.activerecord.backend.impl.postgres named-migration \\
        rhosocial.user_app.ddl.migrations --all \\
        --named-connection connections.production \\
        --record-store user-app-migrations.json

The version names and dependencies match the function-based migrations of
:mod:`rhosocial.user_app.migrations`, so a deployment may move between the two
CLIs without losing its place.
"""

from __future__ import annotations

from typing import Any, Tuple

from rhosocial.user.models.impl.postgres.migration import ForeignKeyRepair, SchemaMigration

from .. import preferences as _preferences  # noqa: F401  (registers app_user_preferences)
from .. import profile as _profile  # noqa: F401  (registers user_infos)
from ..break_glass import BreakGlassRequest
from ..contacts import UserContact, UserSensitive, UserSocialAccount
from ..epoch import RbacEpoch
from ..preferences import UserPreferences
from ..profile import UserInfo
from ..sync_outbox import SyncEvent

__all__ = [
    "UserAppTables",
    "ContactTables",
    "SyncTables",
    "BreakGlassTables",
    "EpochTable",
    "UserAppForeignKeys",
]

V004_MODELS: Tuple[Any, ...] = (UserPreferences,)
V005_MODELS: Tuple[Any, ...] = (UserContact, UserSensitive, UserSocialAccount)
V006_MODELS: Tuple[Any, ...] = (SyncEvent,)
V007_MODELS: Tuple[Any, ...] = (BreakGlassRequest,)
V008_MODELS: Tuple[Any, ...] = (RbacEpoch,)
# ``user_infos`` is part of the framework identity group; keep it in the
# foreign-key repair set so an older database still gets its constraint.
APP_FK_MODELS: Tuple[Any, ...] = (
    (UserInfo,) + V004_MODELS + V005_MODELS + V006_MODELS + V007_MODELS + V008_MODELS
)


class UserAppTables(SchemaMigration):
    """``app_user_preferences`` (``user_infos`` comes with the framework group)."""

    version = "v004_user_app_tables"
    dependencies = []
    models = V004_MODELS


class ContactTables(SchemaMigration):
    """Phone, sensitive profile and registered social accounts."""

    version = "v005_user_app_contact_tables"
    dependencies = ["v004_user_app_tables"]
    models = V005_MODELS


class SyncTables(SchemaMigration):
    """Durable outbox for tracker directory status changes."""

    version = "v006_user_app_sync_tables"
    dependencies = ["v005_user_app_contact_tables"]
    models = V006_MODELS


class BreakGlassTables(SchemaMigration):
    """Two-person break-glass request records."""

    version = "v007_user_app_break_glass"
    dependencies = ["v006_user_app_sync_tables"]
    models = V007_MODELS


class EpochTable(SchemaMigration):
    """Singleton RBAC epoch row."""

    version = "v008_user_app_epoch"
    dependencies = ["v007_user_app_break_glass"]
    models = V008_MODELS


class UserAppForeignKeys(ForeignKeyRepair):
    """Add the application tables' foreign keys to older databases."""

    version = "v009_user_app_foreign_keys"
    dependencies = ["v008_user_app_epoch"]
    models = APP_FK_MODELS
