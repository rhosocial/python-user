# src/rhosocial/user/app/local/bootstrap.py
"""Bind the library's async models to the deployment's database.

The library exposes models, not a process-global connection: an application
chooses the backend and binds both twins. This module is that choice for the
default user application. It is deliberately the only place in the app that
knows about backend class names.

``Settings.connection`` is either a named-connection FQN (the tests/config
style, e.g. ``connections.postgres_18``) or an already-built activerecord
``ConnectionConfig``. The backend class is discovered from the config module:
``rhosocial.activerecord.backend.impl.postgres.config`` implies
``...impl.postgres.backend`` and its ``AsyncPostgresBackend``.
"""

from __future__ import annotations

import importlib
from typing import Any

from rhosocial.user import audit as _audit  # noqa: F401  (registers audit_log)
from rhosocial.user.app.local.break_glass import AsyncBreakGlassRequest
from rhosocial.user.app.local.contacts import (
    AsyncUserContact,
    AsyncUserSensitive,
    AsyncUserSocialAccount,
)
from rhosocial.user.app.local.epoch import AsyncRbacEpoch
from rhosocial.user.app.local.preferences import AsyncUserPreferences
from rhosocial.user.app.local.sync_outbox import AsyncSyncEvent
from rhosocial.user.audit import AsyncAuditLog
from rhosocial.user.identity import deletion as _deletion  # noqa: F401
from rhosocial.user.identity import federation as _federation  # noqa: F401
from rhosocial.user.identity import password as _password  # noqa: F401
from rhosocial.user.identity.deletion import (
    AsyncDeletionRequest,
    AsyncIdentityTombstone,
)
from rhosocial.user.identity.federation import AsyncExternalIdentity
from rhosocial.user.identity.models import AsyncUser
from rhosocial.user.identity.password import AsyncPasswordAuth
from rhosocial.user.rbac import audits as _rbac_audits  # noqa: F401
from rhosocial.user.rbac import groups as _groups  # noqa: F401
from rhosocial.user.rbac import rebac as _rebac  # noqa: F401
from rhosocial.user.rbac.audits import AsyncPermissionAudit
from rhosocial.user.rbac.groups import AsyncGroup, AsyncGroupRole, AsyncUserGroup
from rhosocial.user.rbac.models import (
    AsyncPermission,
    AsyncRole,
    AsyncRolePermission,
    AsyncUserRole,
)
from rhosocial.user.rbac.rebac import AsyncRelationTuple

from .auth import AsyncLoginThrottle, AsyncUserAccessToken, AsyncUserSession
from .profile import AsyncUserInfo

#: Async twins of every registered source. The order matters only for the
#: first entry: ``AsyncUser`` is the model ``configure()`` creates the backend
#: on, and every other twin is pointed at that same backend.
ASYNC_MODELS = (
    AsyncUser,
    AsyncUserInfo,
    AsyncUserPreferences,
    AsyncUserContact,
    AsyncUserSensitive,
    AsyncUserSocialAccount,
    AsyncSyncEvent,
    AsyncBreakGlassRequest,
    AsyncRbacEpoch,
    AsyncPasswordAuth,
    AsyncUserSession,
    AsyncUserAccessToken,
    AsyncLoginThrottle,
    AsyncExternalIdentity,
    AsyncDeletionRequest,
    AsyncIdentityTombstone,
    AsyncRole,
    AsyncPermission,
    AsyncUserRole,
    AsyncRolePermission,
    AsyncGroup,
    AsyncUserGroup,
    AsyncGroupRole,
    AsyncRelationTuple,
    AsyncPermissionAudit,
    AsyncAuditLog,
)


def resolve_connection(connection: Any) -> Any:
    """Turn the settings selector into a concrete ``ConnectionConfig``."""
    if connection is None:
        raise RuntimeError("Settings.connection is required")
    if isinstance(connection, str):
        from rhosocial.activerecord.backend.named_connection import (
            NamedConnectionResolver,
        )

        return NamedConnectionResolver(connection).load().resolve({})
    return connection


def async_backend_for(config: Any) -> Any:
    """The ``Async*Backend`` class that goes with *config*'s module.

    The backend package's ``__init__`` usually re-exports the class, but some
    backends keep the async twin in a submodule (SQLite's ``async_backend``),
    so the package's modules are searched before giving up.
    """
    module = type(config).__module__
    if not module.endswith(".config"):
        raise RuntimeError(
            f"cannot derive a backend from {type(config).__module__!r}; "
            "pass a ConnectionConfig whose module ends in .config"
        )
    fqn = module[: -len(".config")]
    segment = fqn.rsplit(".", 1)[-1].lower()
    expected = f"async{segment}backend"
    backend_package = importlib.import_module(f"{fqn}.backend")
    candidates = [backend_package]
    if hasattr(backend_package, "__path__"):
        import pkgutil

        for found in pkgutil.iter_modules(backend_package.__path__):
            try:
                candidates.append(
                    importlib.import_module(f"{fqn}.backend.{found.name}")
                )
            except ImportError:
                continue
    for candidate in candidates:
        for name, value in vars(candidate).items():
            if (
                isinstance(value, type)
                and name.startswith("Async")
                and name.endswith("Backend")
                and name.lower() == expected
            ):
                return value
    raise RuntimeError(
        f"backend package {fqn!r} exposes no Async{segment.title()}Backend"
    )


async def configure_async_models(connection: Any) -> Any:
    """Configure ``AsyncUser`` and bind every twin; returns the backend."""
    config = resolve_connection(connection)
    backend_class = async_backend_for(config)
    await AsyncUser.configure(config, backend_class)
    backend = AsyncUser.backend()
    for model in ASYNC_MODELS[1:]:
        model.__backend__ = backend
    return backend


__all__ = [
    "ASYNC_MODELS",
    "async_backend_for",
    "configure_async_models",
    "resolve_connection",
]
