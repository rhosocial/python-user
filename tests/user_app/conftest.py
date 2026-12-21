# tests/user_app/conftest.py
"""Fixtures for the bundled local identity application.

The application is async-only. ``USER_TEST_BACKEND``/``USER_TEST_CONNECTION``
select a scenario from ``tests/config/`` when they are set (the CI and the
project's own test workflow do that); otherwise the tests run on a temporary
SQLite file so a targeted run needs no local configuration.

Every fixture configures the same async model set the application's
``bootstrap`` module binds, including the session, access-token and login
throttle tables.
"""

import inspect
import os
from typing import Any, Dict

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from rhosocial.activerecord.backend.migration import MigrationDirection

from rhosocial.user.app.local.bootstrap import ASYNC_MODELS, configure_async_models
from rhosocial.user.app.local.migrations import run_migrations_async
from rhosocial.user.app.local.settings import Settings
from rhosocial.user.app.local.web import create_web_app
from rhosocial.user.schema import drop_all_async

OPERATOR_TOKEN = "v0-operator-token"
ADMIN_PASSWORD = "correct horse battery"


def _connection_config(tmp_path):
    from rhosocial.activerecord.backend.named_connection import (
        NamedConnectionResolver,
    )

    fqn = os.environ.get("USER_TEST_CONNECTION")
    if fqn:
        return NamedConnectionResolver(fqn).load().resolve({})
    from rhosocial.activerecord.backend.impl.sqlite.config import (
        SQLiteConnectionConfig,
    )

    return SQLiteConnectionConfig(database=str(tmp_path / "user_test.db"))


async def _close(backend) -> None:
    closed = backend.disconnect()
    if inspect.isawaitable(closed):
        await closed


async def _reset() -> None:
    for model in ASYNC_MODELS:
        model.__backend__ = None


async def _seed() -> Dict[str, Any]:
    from rhosocial.user.app.local.preferences import ensure_preferences_async
    from rhosocial.user.app.local.profile import create_user_async
    from rhosocial.user.identity.password import set_password_async
    from rhosocial.user.rbac.audits import AsyncPermissionAudit
    from rhosocial.user.rbac.groups import AsyncGroup
    from rhosocial.user.rbac.models import (
        AsyncPermission,
        AsyncRole,
        AsyncRolePermission,
    )

    user = await create_user_async("alice", "alice@example.io", display_name="Alice")
    await set_password_async(user, "alice password")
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


@pytest.fixture
def operator_token() -> str:
    return OPERATOR_TOKEN


@pytest.fixture
def settings() -> Settings:
    return Settings(
        connection=None,
        bearer_token=OPERATOR_TOKEN,
        trusted_domains=("testserver",),
        session_secure=False,
    )


@pytest_asyncio.fixture
async def db(tmp_path):
    backend = await configure_async_models(_connection_config(tmp_path))
    try:
        await drop_all_async(backend)
        await run_migrations_async(backend)
        yield backend
    finally:
        try:
            await run_migrations_async(backend, MigrationDirection.DOWN)
        except Exception:
            await drop_all_async(backend)
        try:
            await _close(backend)
        finally:
            await _reset()


@pytest_asyncio.fixture
async def seeded(db) -> Dict[str, Any]:
    return await _seed()


@pytest_asyncio.fixture
async def client(db, settings) -> AsyncClient:
    """An in-process HTTP client sharing the test's event loop."""
    app = create_web_app(settings, configure_models=False)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


@pytest_asyncio.fixture
async def admin(db):
    """The first identity administrator, holding the wildcard permission."""
    from rhosocial.user.app.local.admin import create_identity_admin_async
    from rhosocial.user.rbac.models import (
        AsyncPermission,
        AsyncRole,
        AsyncRolePermission,
    )

    user = await create_identity_admin_async(
        "admin", "admin@example.com", ADMIN_PASSWORD
    )
    roles = await AsyncRole.query().where(AsyncRole.c.name == "identity_admin").all()
    permission = AsyncPermission(name="*:*", resource="*", action="*")
    await permission.save()
    await AsyncRolePermission(role_id=roles[0].id, permission_id=permission.id).save()
    return user
