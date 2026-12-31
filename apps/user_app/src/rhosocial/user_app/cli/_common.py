# apps/user_app/src/rhosocial/user_app/cli/_common.py
"""Shared CLI plumbing: FQN-based backend/connection resolution.

Resolution precedence:
1. explicit flags   --backend / --connection
2. environment      <BRAND>_USER_BACKEND / <BRAND>_USER_CONNECTION (the
                    pre-brand USER_* names stay aliases for one release)
3. derivation       backend module derived from the connection config's
                    module path (config classes ship inside backend packages)
"""

import importlib
import sys

from rhosocial.user.models.identity.models import User
from rhosocial.user_app.contacts import UserContact, UserSensitive, UserSocialAccount
from rhosocial.user_app.break_glass import BreakGlassRequest
from rhosocial.user_app.epoch import RbacEpoch
from rhosocial.user_app.sync_outbox import SyncEvent
from rhosocial.user_app.profile import UserInfo
from rhosocial.user_app.preferences import UserPreferences
from rhosocial.user.models.identity import password as _password  # noqa: F401
from rhosocial.user.models.identity import federation as _federation  # noqa: F401
from rhosocial.user.models.identity import token as _token  # noqa: F401
from rhosocial.user.models.identity.password import PasswordAuth
from rhosocial.user.models.identity.token import LocalToken
from rhosocial.user.models.identity.federation import ExternalIdentity
from rhosocial.user.models.rbac.models import (
    Role, Permission, UserRole, RolePermission,
)
from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup
from rhosocial.user.models.rbac.rebac import RelationTuple
from rhosocial.user.audit import AuditLog
from rhosocial.user import audit as _audit  # noqa: F401  (subscribes writer)

SYNC_MODELS = [
    User, UserInfo, UserContact, UserSensitive, UserSocialAccount,
    UserPreferences,
    SyncEvent, BreakGlassRequest, RbacEpoch,
    PasswordAuth, ExternalIdentity,
    LocalToken,
    Role, Permission, UserRole, RolePermission,
    Group, GroupRole, UserGroup, RelationTuple,
    AuditLog,
]

DEFAULT_BACKEND = "rhosocial.activerecord.backend.impl.sqlite"


def add_connection_args(p):
    p.add_argument("--backend", default=None,
                   help="Backend module FQN "
                        "(or set USER_BACKEND env var)")
    p.add_argument("--connection", default=None,
                   help="Named-connection FQN returning a ConnectionConfig "
                        "(or set USER_CONNECTION env var)")


def _discover_backend(fqn: str):
    """Resolve (SyncBackend, ConnectionConfig) from a backend package FQN.

    Since activerecord 1.0.0.dev30 a backend is a PEP 420 namespace package:
    classes live in ``<fqn>.backend`` and the connection config in
    ``<fqn>.config``, while the package root exports nothing.
    """
    segment = fqn.rsplit(".", 1)[-1].lower()
    backend_mod = importlib.import_module(f"{fqn}.backend")
    config_mod = importlib.import_module(f"{fqn}.config")

    sync_candidates = [
        obj for name, obj in vars(backend_mod).items()
        if isinstance(obj, type) and name.endswith("Backend")
        and not name.startswith("Async")
    ]
    sync_cls = next(
        (obj for obj in sync_candidates
         if obj.__name__.lower() == f"{segment}backend"),
        sync_candidates[0] if sync_candidates else None,
    )
    config_candidates = [
        obj for name, obj in vars(config_mod).items()
        if isinstance(obj, type) and name.endswith("ConnectionConfig")
        and name != "ConnectionConfig"
    ]
    config_cls = next(
        (obj for obj in config_candidates
         if obj.__name__.lower() == f"{segment}connectionconfig"),
        config_candidates[0] if config_candidates else None,
    )
    if sync_cls is None or config_cls is None:
        raise RuntimeError(
            f"backend package {fqn} lacks Backend/ConnectionConfig classes")
    return sync_cls, config_cls


def _derive_backend_fqn(config) -> str:
    module = type(config).__module__
    if module.endswith(".config"):
        return module.rsplit(".config", 1)[0]
    return module.rsplit(".", 1)[0]


def resolve_backend(args):
    """Configure all models against the resolved backend; return it.

    PostgreSQL is the only supported backend. SQLite stays reachable as the
    zero-configuration default (an in-memory database) for local inspection;
    it is not a deployment backend.

    Exit codes: 2 missing FQN entirely, 1 resolution failure.
    """
    from rhosocial.activerecord.backend.named_connection import (
        NamedConnectionResolver,
    )
    from rhosocial.user_app.settings import EnvironmentNames

    names = EnvironmentNames.from_environment()
    conn_fqn = getattr(args, "connection", None) or names.read("CONNECTION")
    backend_fqn = getattr(args, "backend", None) or names.read("BACKEND")
    db_host = names.read("DB_HOST").strip()

    if not conn_fqn and not backend_fqn and not db_host:
        print("Error: --connection/--backend FQN, "
              f"{names.key('CONNECTION')}/{names.key('BACKEND')}, "
              "or the DB_* block required",
              file=sys.stderr)
        sys.exit(2)

    try:
        if conn_fqn:
            config = NamedConnectionResolver(conn_fqn).load().resolve({})
        elif db_host:
            # Container deployment: the app and this CLI read the same
            # DB_* block, so `rar-user init` works in the image too.
            from rhosocial.activerecord.backend.impl.postgres.config import (
                PostgresConnectionConfig,
            )
            config = PostgresConnectionConfig(
                host=db_host,
                port=int(names.read("DB_PORT", "5432")),
                database=names.read("DB_NAME", "user"),
                username=names.read("DB_USER", "user"),
                password=names.read("DB_PASSWORD", ""),
                sslmode=names.read("DB_SSLMODE", "disable"),
            )
        else:
            # Backend-only invocation: SQLite gets an in-memory database;
            # other backends need a real connection config.
            if backend_fqn.rsplit(".", 1)[-1] != "sqlite":
                print("Error: non-sqlite backends require --connection "
                      "or the DB_* block", file=sys.stderr)
                sys.exit(2)
            cfg_mod = importlib.import_module(backend_fqn + ".config")
            config = cfg_mod.SQLiteConnectionConfig(database=":memory:")
        if not backend_fqn:
            backend_fqn = _derive_backend_fqn(config)
        sync_cls, _ = _discover_backend(backend_fqn)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"Error resolving backend/connection: {exc}", file=sys.stderr)
        sys.exit(1)

    User.configure(config, sync_cls)
    backend = User.backend()
    for model in SYNC_MODELS[1:]:
        model.__backend__ = backend
    return backend
