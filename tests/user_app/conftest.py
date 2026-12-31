# tests/user_app/conftest.py
"""PostgreSQL-backed fixtures for the default application's tests.

The application is async-only, so the schema is built for the async models
through the same scenario loader ``tests/rbac`` uses: ``USER_TEST_BACKEND``
selects the backend package and ``USER_TEST_CONNECTION`` a named connection
from ``tests/config/``.  The CLI shell runs on its own event loop (the shell
calls ``run_until_complete`` internally), so ``cli_env`` owns a loop shared by
the database setup and the command execution.
"""

import asyncio
import importlib
import os
import sys
from dataclasses import dataclass
from typing import Any, Dict, Optional

import pytest
import pytest_asyncio

from rhosocial.activerecord.backend.migration import MigrationDirection
from rhosocial.user import audit as _audit  # noqa: F401  (registers audit_log)
from rhosocial.user.audit import AsyncAuditLog
from rhosocial.user.models.identity import deletion as _deletion  # noqa: F401
from rhosocial.user.models.identity import federation as _federation  # noqa: F401
from rhosocial.user.models.identity import password as _password  # noqa: F401
from rhosocial.user.models.identity.deletion import AsyncDeletionRequest, AsyncIdentityTombstone
from rhosocial.user.models.identity.federation import AsyncExternalIdentity
from rhosocial.user.models.identity.token import AsyncLocalToken
from rhosocial.user.models.identity.models import AsyncUser
from rhosocial.user.models.identity.password import AsyncPasswordAuth
from rhosocial.user_app.contacts import (
    AsyncUserContact,
    AsyncUserSensitive,
    AsyncUserSocialAccount,
)
from rhosocial.user_app.preferences import AsyncUserPreferences
from rhosocial.user_app.break_glass import AsyncBreakGlassRequest
from rhosocial.user_app.epoch import AsyncRbacEpoch
from rhosocial.user_app.sync_outbox import AsyncSyncEvent
from rhosocial.user_app.profile import AsyncUserInfo
from rhosocial.user_app.migrations import run_migrations_async
from rhosocial.user.models.rbac import audits as _rbac_audits  # noqa: F401
from rhosocial.user.models.rbac import groups as _groups  # noqa: F401
from rhosocial.user.models.rbac import rebac as _rebac  # noqa: F401
from rhosocial.user.models.rbac.audits import AsyncPermissionAudit
from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncGroupRole, AsyncUserGroup
from rhosocial.user.models.rbac.models import (
    AsyncPermission,
    AsyncRole,
    AsyncRolePermission,
    AsyncUserRole,
)
from rhosocial.user.models.rbac.rebac import AsyncRelationTuple
from rhosocial.user.models.impl.postgres.schema import drop_all_async
from rhosocial.user_app import Settings, build_application

#: Async twins of every registered source; the migration group creates the
#: matching tables, so each twin must know the same backend.
ASYNC_MODELS = [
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
    AsyncExternalIdentity,
    AsyncLocalToken,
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
]

OPERATOR_TOKEN = "v0-operator-token"


def _discover_backend(fqn: str):
    """Resolve (AsyncBackend, ConnectionConfig) from a backend package FQN."""
    segment = fqn.rsplit(".", 1)[-1].lower()
    backend_mod = importlib.import_module(f"{fqn}.backend")
    config_mod = importlib.import_module(f"{fqn}.config")

    sync_cls = next(
        (
            obj
            for name, obj in vars(backend_mod).items()
            if isinstance(obj, type)
            and name.endswith("Backend")
            and not name.startswith("Async")
            and obj.__name__.lower() == f"{segment}backend"
        ),
        None,
    )
    if sync_cls is None:
        raise RuntimeError(f"backend package {fqn} exposes no *Backend class")
    async_cls = getattr(backend_mod, f"Async{sync_cls.__name__}", None)

    config_cls = next(
        (
            obj
            for name, obj in vars(config_mod).items()
            if isinstance(obj, type)
            and name.endswith("ConnectionConfig")
            and name != "ConnectionConfig"
            and obj.__name__.lower() == f"{segment}connectionconfig"
        ),
        None,
    )
    if config_cls is None:
        raise RuntimeError(f"backend package {fqn} exposes no *ConnectionConfig class")
    return async_cls, config_cls


def _connection_config():
    from rhosocial.activerecord.backend.named_connection import NamedConnectionResolver

    fqn = os.environ.get("USER_TEST_CONNECTION")
    if not fqn:
        raise RuntimeError(
            "USER_TEST_CONNECTION must name a tests/config scenario "
            "(e.g. connections.local_exts_19)"
        )
    return NamedConnectionResolver(fqn).load().resolve({})


async def _configure():
    fqn = os.environ.get("USER_TEST_BACKEND")
    if not fqn:
        raise RuntimeError("USER_TEST_BACKEND must name the backend package")
    async_cls, _ = _discover_backend(fqn)
    if async_cls is None:
        raise RuntimeError(f"backend package {fqn} exposes no async twin")
    await AsyncUser.configure(_connection_config(), async_cls)
    backend = AsyncUser.backend()
    for model in ASYNC_MODELS[1:]:
        model.__backend__ = backend
    return backend


async def _reset() -> None:
    for model in ASYNC_MODELS:
        model.__backend__ = None


async def _create_schema(backend) -> None:
    await drop_all_async(backend)
    await run_migrations_async(backend)


async def _drop_schema(backend) -> None:
    try:
        await run_migrations_async(backend, MigrationDirection.DOWN)
    except Exception:
        await drop_all_async(backend)


async def _seed() -> Dict[str, Any]:
    from rhosocial.user_app.profile import create_user_async
    from rhosocial.user.models.rbac.audits import AsyncPermissionAudit
    from rhosocial.user.models.rbac.groups import AsyncGroup
    from rhosocial.user.models.rbac.models import (
        AsyncPermission,
        AsyncRole,
        AsyncRolePermission,
    )

    user = await create_user_async("alice", "alice@example.io", display_name="Alice")
    from rhosocial.user_app.preferences import ensure_preferences_async

    await ensure_preferences_async(user)
    role = AsyncRole(name="admin", description="administrator")
    await role.save()
    permission = AsyncPermission(name="read_doc", resource="doc", action="read")
    await permission.save()
    await AsyncRolePermission(role_id=role.id, permission_id=permission.id).save()
    group = AsyncGroup(name="engineering")
    await group.save()
    await AsyncPermissionAudit(
        user_id=user.id,
        action="read",
        resource="doc",
        allowed=True,
        reason="seed",
    ).save()
    return {
        "user_id": user.id,
        "role_id": role.id,
        "permission_id": permission.id,
        "group_id": group.id,
    }


@dataclass
class CliEnv:
    """One event loop shared by the CLI test's setup and its command run."""

    loop: asyncio.AbstractEventLoop
    ids: Dict[str, Any]


@pytest.fixture
def operator_token() -> str:
    return OPERATOR_TOKEN


@pytest.fixture
def settings() -> Settings:
    return Settings(
        connection=os.environ.get("USER_TEST_CONNECTION", ""),
        bearer_token=OPERATOR_TOKEN,
        trusted_domains=("testserver",),
    )


@pytest.fixture
def application(settings: Settings):
    return build_application(settings)


@pytest_asyncio.fixture
async def db():
    backend = await _configure()
    try:
        await _create_schema(backend)
        yield backend
    finally:
        try:
            await _drop_schema(backend)
        finally:
            await _reset()


@pytest_asyncio.fixture
async def seeded(db) -> Dict[str, Any]:
    return await _seed()


@pytest.fixture
def cli_env() -> CliEnv:
    policy = asyncio.get_event_loop_policy()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    backend: Optional[Any] = None
    try:
        backend = loop.run_until_complete(_configure())
        loop.run_until_complete(_create_schema(backend))
        ids = loop.run_until_complete(_seed())
        yield CliEnv(loop=loop, ids=ids)
    finally:
        try:
            if backend is not None:
                loop.run_until_complete(_drop_schema(backend))
        finally:
            loop.run_until_complete(_reset())
            loop.close()
            asyncio.set_event_loop_policy(policy)
