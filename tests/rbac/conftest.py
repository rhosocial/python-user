# tests/rhosocial/activerecord_test/rbac/conftest.py
"""Pytest configuration: backend-agnostic identity/RBAC test setup.

The schema is defined once in `rhosocial.user.models.impl.postgres.schema` (public API, also
usable by application migrations) and compiled through the backend's own
dialect — no raw SQL strings. Sync and async use separate backend instances
(they cannot share an in-memory DB), so each fixture is self-contained.

Backend + connection selection:

- ``USER_TEST_BACKEND``: fully-qualified backend package name, e.g.
  ``rhosocial.activerecord.backend.impl.mysql``. Classes resolve from
  ``<fqn>.backend`` and the connection config from ``<fqn>.config`` (every
  backend is a PEP 420 namespace package since activerecord 1.0.0.dev30).
  Defaults to ``rhosocial.activerecord.backend.impl.sqlite`` (in-memory,
  zero setup).
- ``USER_TEST_CONNECTION``: named-connection FQN — a Python callable (function
  or ``__call__`` instance) that returns a ``ConnectionConfig``. Resolved via
  the core library's ``NamedConnectionResolver``. When omitted, falls back to
  the first scenario in the sibling backend repo's
  ``tests/config/<name>_scenarios.yaml`` (local dev), or SQLite in-memory.

Supported backends: SQLite / PostgreSQL / MySQL / MariaDB (Firebird
best-effort). If the backend or connection is unavailable, tests are skipped
(``pytest.skip``) rather than failing.
"""

import importlib
import logging
import os
from pathlib import Path
from typing import Any, List, Tuple, Type

import pytest
import pytest_asyncio

_DEFAULT_BACKEND = "rhosocial.activerecord.backend.impl.sqlite"

log = logging.getLogger(__name__)


def _discover_backend(fqn: str) -> Tuple[Any, Any, Any]:
    """Resolve (SyncBackend, AsyncBackend, ConnectionConfig) from a package FQN.

    Since ``rhosocial-activerecord`` 1.0.0.dev30 every backend is a PEP 420
    namespace package: classes live in ``<fqn>.backend`` and the connection
    config in ``<fqn>.config``; the package root exports nothing. An
    unresolvable backend is a configuration error, not a reason to skip --
    skipping here is how a whole suite reports green while running nothing.
    """
    segment = fqn.rsplit(".", 1)[-1].lower()
    backend_mod = importlib.import_module(f"{fqn}.backend")
    config_mod = importlib.import_module(f"{fqn}.config")

    sync_candidates = [
        obj
        for name, obj in vars(backend_mod).items()
        if isinstance(obj, type)
        and name.endswith("Backend")
        and not name.startswith("Async")
    ]
    sync_cls = next(
        (obj for obj in sync_candidates if obj.__name__.lower() == f"{segment}backend"),
        sync_candidates[0] if sync_candidates else None,
    )
    if sync_cls is None:
        raise RuntimeError(f"backend package {fqn} exposes no *Backend class")

    try:
        async_cls = getattr(backend_mod, f"Async{sync_cls.__name__}")
    except (AttributeError, ImportError):
        # The async driver ships as an optional extra; sync-only is supported.
        async_cls = None

    config_candidates = [
        obj
        for name, obj in vars(config_mod).items()
        if isinstance(obj, type)
        and name.endswith("ConnectionConfig")
        and name != "ConnectionConfig"
    ]
    config_cls = next(
        (
            obj
            for obj in config_candidates
            if obj.__name__.lower() == f"{segment}connectionconfig"
        ),
        config_candidates[0] if config_candidates else None,
    )
    if config_cls is None:
        raise RuntimeError(f"backend package {fqn} exposes no *ConnectionConfig class")

    return sync_cls, async_cls, config_cls


def _resolve_named_connection(fqn: str):
    """Resolve a named-connection FQN via NamedConnectionResolver."""
    from rhosocial.activerecord.backend.named_connection import (
        NamedConnectionResolver,
    )

    return NamedConnectionResolver(fqn).load().resolve({})


def _scenario_config(fqn: str, config_cls):
    """Local dev fallback: load the first scenario from the sibling backend
    repo's tests/config/<name>_scenarios.yaml and build a config instance."""
    backend_name = fqn.rsplit(".", 1)[-1]
    repo_root = Path(__file__).resolve().parents[2]
    yaml_path = (
        repo_root.parent
        / f"python-activerecord-{backend_name}"
        / "tests"
        / "config"
        / f"{backend_name}_scenarios.yaml"
    )
    try:
        import yaml

        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        scenarios = data.get("scenarios") or {}
        if not scenarios:
            return None
        kw = dict(next(iter(scenarios.values())))
        return config_cls(**kw)
    except Exception:
        return None


def _build_backends():
    """Return (sync_cls, async_cls, sync_config, async_config, mt_config)."""
    fqn = os.environ.get("USER_TEST_BACKEND", _DEFAULT_BACKEND)
    sync_cls, async_cls, config_cls = _discover_backend(fqn)

    if fqn.endswith(".sqlite"):
        from rhosocial.activerecord.backend.impl.sqlite.config import (
            SQLiteConnectionConfig,
        )

        return (
            sync_cls,
            async_cls,
            SQLiteConnectionConfig(database=":memory:"),
            SQLiteConnectionConfig(database=":memory:"),
            SQLiteConnectionConfig(database=":memory:", check_same_thread=False),
        )

    # 1. Named-connection FQN (CI + app integration). An explicitly requested
    #    connection that cannot be resolved is a configuration error — skipping
    #    here is how a whole matrix reports green while running nothing.
    conn_fqn = os.environ.get("USER_TEST_CONNECTION")
    if conn_fqn:
        try:
            config = _resolve_named_connection(conn_fqn)
        except Exception as exc:
            raise RuntimeError(
                f"named connection {conn_fqn} could not be resolved: {exc}"
            ) from exc
        return sync_cls, async_cls, config, config, config

    # 2. Sibling yaml scenario (local dev)
    config = _scenario_config(fqn, config_cls)
    if config is not None:
        return sync_cls, async_cls, config, config, config

    # 3. Nothing available — skip
    pytest.skip(
        f"no connection for {fqn}: set USER_TEST_CONNECTION or place a "
        f"scenario yaml in the sibling repo's tests/config/"
    )


_BACKEND_CLASSES = None


def _probes():
    global _BACKEND_CLASSES
    if _BACKEND_CLASSES is None:
        _BACKEND_CLASSES = _build_backends()
    return _BACKEND_CLASSES


from rhosocial.activerecord.backend.migration import (  # noqa: E402
    MigrationDirection,
)

from rhosocial.user import audit as _audit  # noqa: E402,F401
from rhosocial.user.audit import AsyncAuditLog, AuditLog  # noqa: E402
from rhosocial.user.models.identity import deletion as _deletion  # noqa: E402,F401
from rhosocial.user.models.identity import federation as _fed  # noqa: E402,F401
from rhosocial.user.models.identity import password as _pw  # noqa: E402,F401
from rhosocial.user.models.identity import token as _tok  # noqa: E402,F401
from rhosocial.user.models.identity.deletion import (  # noqa: E402
    AsyncDeletionRequest,
    AsyncIdentityTombstone,
    DeletionRequest,
    IdentityTombstone,
)
from rhosocial.user.models.identity.federation import (  # noqa: E402
    AsyncExternalIdentity,
    ExternalIdentity,
)
from rhosocial.user.models.identity.models import AsyncUser, User  # noqa: E402
from rhosocial.user.models.identity.password import (  # noqa: E402
    AsyncPasswordAuth,
    PasswordAuth,
)
from rhosocial.user.models.identity.token import (  # noqa: E402
    AsyncLocalToken,
    LocalToken,
)
from rhosocial.user_app.contacts import (  # noqa: E402
    AsyncUserContact,
    AsyncUserSensitive,
    AsyncUserSocialAccount,
    UserContact,
    UserSensitive,
    UserSocialAccount,
)
from rhosocial.user_app.epoch import (  # noqa: E402
    AsyncRbacEpoch,
    RbacEpoch,
)
from rhosocial.user_app.break_glass import (  # noqa: E402
    AsyncBreakGlassRequest,
    BreakGlassRequest,
)
from rhosocial.user_app.sync_outbox import (  # noqa: E402
    AsyncSyncEvent,
    SyncEvent,
)
from rhosocial.user_app.preferences import (  # noqa: E402
    AsyncUserPreferences,
    UserPreferences,
)
from rhosocial.user_app.profile import (  # noqa: E402
    AsyncUserInfo,
    UserInfo,
)
from rhosocial.user_app.migrations import (  # noqa: E402
    run_migrations,
    run_migrations_async,
)
from rhosocial.user.models.impl.postgres.migration import (  # noqa: E402
    run_migrations as run_core_migrations,
    run_migrations_async as run_core_migrations_async,
)
from rhosocial.user.models.rbac import audits as _audits  # noqa: E402,F401
from rhosocial.user.models.rbac import groups as _groups  # noqa: E402,F401
from rhosocial.user.models.rbac import rebac as _rebac  # noqa: E402,F401
from rhosocial.user.models.rbac.audits import (  # noqa: E402
    AsyncPermissionAudit,
    PermissionAudit,
)
from rhosocial.user.models.rbac.groups import (  # noqa: E402
    AsyncGroup,
    AsyncGroupRole,
    AsyncUserGroup,
    Group,
    GroupRole,
    UserGroup,
)
from rhosocial.user.models.rbac.models import (  # noqa: E402
    AsyncPermission,
    AsyncRole,
    AsyncRolePermission,
    AsyncUserRole,
    Permission,
    Role,
    RolePermission,
    UserRole,
)
from rhosocial.user.models.rbac.rebac import (  # noqa: E402
    AsyncRelationTuple,
    RelationTuple,
)
from rhosocial.user.models.impl.postgres.schema import drop_all, drop_all_async  # noqa: E402

SYNC_MODELS: List[Type] = [
    User,
    UserInfo,
    UserPreferences,
    UserContact,
    UserSensitive,
    UserSocialAccount,
    SyncEvent,
    BreakGlassRequest,
    RbacEpoch,
    PasswordAuth,
    ExternalIdentity,
    LocalToken,
    DeletionRequest,
    IdentityTombstone,
    Role,
    Permission,
    UserRole,
    RolePermission,
    Group,
    UserGroup,
    GroupRole,
    RelationTuple,
    PermissionAudit,
    AuditLog,
]
ASYNC_MODELS: List[Type] = [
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


def _configure_sync() -> object:
    sync_cls, _, config, _, _ = _probes()
    User.configure(config, sync_cls)
    backend = User.backend()
    for model in SYNC_MODELS[1:]:
        model.__backend__ = backend
    return backend


def _configure_sync_multithread() -> object:
    """Like _configure_sync but allows cross-thread connections (FastAPI
    runs sync endpoints in a worker threadpool)."""
    sync_cls, _, _, _, config_mt = _probes()
    User.configure(config_mt, sync_cls)
    backend = User.backend()
    for model in SYNC_MODELS[1:]:
        model.__backend__ = backend
    return backend


def _reset_sync() -> None:
    for model in SYNC_MODELS:
        model.__backend__ = None


async def _configure_async() -> object:
    _, async_cls, _, config_a, _ = _probes()
    if async_cls is None:
        pytest.skip("selected backend provides no async backend class")
    try:
        await AsyncUser.configure(config_a, async_cls)
    except ImportError as exc:
        pytest.skip(f"async driver unavailable: {exc}")
    backend = AsyncUser.backend()
    for model in ASYNC_MODELS[1:]:
        model.__backend__ = backend
    return backend


def _reset_async() -> None:
    for model in ASYNC_MODELS:
        model.__backend__ = None


def _fixture_failure(exc: Exception) -> None:
    """A schema could not be (re)built on the selected backend.

    When a connection was configured explicitly — CI always does, via
    ``USER_TEST_CONNECTION`` — this is a failure: skipping here is how five
    backends once reported green while running none of the DB tests. Without
    an explicit connection the suite is on a best-effort local fallback, and
    skipping is the honest answer.
    """
    if os.environ.get("USER_TEST_CONNECTION"):
        raise exc
    pytest.skip(f"backend unreachable: {exc}")


@pytest.fixture
def sync_db():
    """Fresh schema on the selected backend for sync models."""
    backend = _configure_sync()
    try:
        drop_all(backend)
        run_migrations(backend)
    except Exception as exc:
        _reset_sync()
        _fixture_failure(exc)
        return
    yield backend
    try:
        run_migrations(backend, MigrationDirection.DOWN)
    except Exception:
        drop_all(backend)
    _reset_sync()
    if hasattr(backend, "disconnect"):
        try:
            backend.disconnect()
        except Exception:
            pass


@pytest.fixture
def core_sync_db():
    """Fresh framework-only schema: the core migration group by itself.

    The application group adds tables that point at ``users``, so a core-only
    round trip must run on a schema the application group has not touched.
    """
    backend = _configure_sync()
    try:
        drop_all(backend)
        run_core_migrations(backend)
    except Exception as exc:
        _reset_sync()
        _fixture_failure(exc)
        return
    yield backend
    try:
        run_core_migrations(backend, MigrationDirection.DOWN)
    finally:
        drop_all(backend)
        _reset_sync()
        if hasattr(backend, "disconnect"):
            try:
                backend.disconnect()
            except Exception:
                pass


@pytest.fixture
def sync_db_mt():
    """Same as sync_db but thread-shareable (for TestClient/threadpool use)."""
    backend = _configure_sync_multithread()
    try:
        drop_all(backend)
        run_migrations(backend)
    except Exception as exc:
        _reset_sync()
        _fixture_failure(exc)
        return
    yield backend
    try:
        run_migrations(backend, MigrationDirection.DOWN)
    except Exception:
        drop_all(backend)
    _reset_sync()
    if hasattr(backend, "disconnect"):
        try:
            backend.disconnect()
        except Exception:
            pass


@pytest_asyncio.fixture
async def core_async_db():
    """Asynchronous counterpart of :func:`core_sync_db`."""
    backend = await _configure_async()
    try:
        await drop_all_async(backend)
        await run_core_migrations_async(backend)
    except Exception as exc:
        _reset_async()
        _fixture_failure(exc)
        return
    yield backend
    try:
        await run_core_migrations_async(backend, MigrationDirection.DOWN)
    finally:
        await drop_all_async(backend)
        _reset_async()
        if hasattr(backend, "disconnect"):
            try:
                await backend.disconnect()
            except Exception:
                pass


@pytest_asyncio.fixture
async def async_db():
    """Fresh schema on the selected backend for async models."""
    backend = await _configure_async()
    try:
        await drop_all_async(backend)
        await run_migrations_async(backend)
    except Exception as exc:
        _reset_async()
        _fixture_failure(exc)
        return
    yield backend
    try:
        await run_migrations_async(backend, MigrationDirection.DOWN)
    except Exception:
        await drop_all_async(backend)
    _reset_async()
    if hasattr(backend, "disconnect"):
        try:
            await backend.disconnect()
        except Exception:
            pass
