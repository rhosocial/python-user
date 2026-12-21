# src/rhosocial/user/app/local/serve.py
"""Zero-argument factories and the environment seam for the local app.

``uvicorn rhosocial.user.app.local.web:from_environment --factory`` and the
``rar-user serve`` command both need a callable that reads the deployment's
environment.  This module is that seam: it only reads the deployment's own
``USER_*`` variables, validates the identity system name once, and hands a
:class:`Settings` object to :func:`rhosocial.user.app.local.web.create_web_app`.

Nothing here invents a database or a credential: a deployment without a
connection fails at startup with the missing-connection message, and an
``identity_system`` that this build does not provide is rejected before any
request is served.
"""

from __future__ import annotations

import os
from typing import Any, Tuple
from urllib.parse import urlsplit

from .settings import Settings

#: Identity systems this distribution implements. The name is selected once
#: at deployment time and never switched per request.
BUILTIN_IDENTITY_SYSTEMS: Tuple[str, ...] = ("local", "agentplane")


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _trusted_domains() -> Tuple[str, ...]:
    """Hosts the shell may build absolute links for.

    ``USER_TRUSTED_DOMAINS`` (comma separated) wins; otherwise the host of
    ``USER_PUBLIC_URL`` is used, which is what a deployment already sets.
    """
    configured = os.environ.get("USER_TRUSTED_DOMAINS", "")
    if configured:
        return tuple(part.strip() for part in configured.split(",") if part.strip())
    public = os.environ.get("USER_PUBLIC_URL", "").strip()
    host = urlsplit(public).netloc if public else ""
    return (host,) if host else ()


def _connection_from_env() -> Any:
    """The database selector: ``USER_CONNECTION``, SQLite, or ``USER_DB_*``.

    ``USER_CONNECTION`` is a named-connection FQN resolved by the library's
    own resolver.  A standalone deployment normally publishes either a SQLite
    file (``USER_SQLITE_PATH``) or the PostgreSQL coordinates below.
    """
    configured = os.environ.get("USER_CONNECTION") or None
    if configured:
        return configured
    sqlite_path = os.environ.get("USER_SQLITE_PATH", "").strip()
    if sqlite_path:
        from rhosocial.activerecord.backend.impl.sqlite.config import (
            SQLiteConnectionConfig,
        )

        return SQLiteConnectionConfig(database=sqlite_path)
    host = os.environ.get("USER_DB_HOST", "").strip()
    if not host:
        return None
    from rhosocial.activerecord.backend.impl.postgres.config import (
        PostgresConnectionConfig,
    )

    return PostgresConnectionConfig(
        host=host,
        port=_int_env("USER_DB_PORT", 5432),
        database=os.environ.get("USER_DB_NAME", "user"),
        username=os.environ.get("USER_DB_USER", "user_app"),
        password=os.environ.get("USER_DB_PASSWORD", ""),
        sslmode=os.environ.get("USER_DB_SSLMODE", "disable"),
    )


def _identity_system() -> str:
    """The one identity system this deployment selected.

    A name that is neither built in nor provided by an installed adapter is
    rejected here rather than silently falling back: the identity system is
    fixed for the life of the deployment.
    """
    selected = os.environ.get("USER_IDENTITY_SYSTEM", "local").strip() or "local"
    if selected not in BUILTIN_IDENTITY_SYSTEMS:
        raise RuntimeError(
            f"USER_IDENTITY_SYSTEM={selected!r} is not a registered identity "
            f"system (built in: {', '.join(BUILTIN_IDENTITY_SYSTEMS)})"
        )
    return selected


def settings_from_environment() -> Settings:
    """Read the deployment environment into :class:`Settings`."""
    identity_system = _identity_system()
    if identity_system != "local":
        raise RuntimeError(
            f"the local application cannot run identity system {identity_system!r}; "
            "use rhosocial.user.app.agentplane for the Keycloak-backed system"
        )
    return Settings(
        connection=_connection_from_env(),
        bearer_token=os.environ.get("USER_STATIC_BEARER", ""),
        trusted_domains=_trusted_domains(),
        identity_system=identity_system,
        session_secret=os.environ.get("USER_SESSION_SECRET", ""),
        session_cookie=os.environ.get("USER_SESSION_COOKIE", "RHOSOCIAL_SESSION"),
        session_secure=_bool_env("USER_SESSION_SECURE", True),
        session_ttl_seconds=_int_env("USER_SESSION_TTL_SECONDS", 3600),
        cookie_domain=os.environ.get("USER_COOKIE_DOMAIN", ""),
        csrf_cookie=os.environ.get("USER_CSRF_COOKIE", "csrf_token"),
        password_min_length=_int_env("USER_PASSWORD_MIN_LENGTH", 8),
        login_max_failures=_int_env("USER_LOGIN_MAX_FAILURES", 5),
        login_window_seconds=_int_env("USER_LOGIN_WINDOW_SECONDS", 900),
        login_lockout_seconds=_int_env("USER_LOGIN_LOCKOUT_SECONDS", 300),
        step_up_ttl_seconds=_int_env("USER_STEP_UP_TTL_SECONDS", 900),
        access_token_ttl_seconds=_int_env("USER_ACCESS_TOKEN_TTL_SECONDS", 0),
        locale_mode=os.environ.get("USER_LOCALE_MODE", "auto"),
        locale=os.environ.get("USER_LOCALE", "en"),
        locales_extra=os.environ.get("USER_LOCALES_EXTRA", ""),
    )


def from_environment():
    """Zero-argument application factory reading the ``USER_*`` variables."""
    from .web import create_web_app

    return create_web_app(settings_from_environment())


__all__ = [
    "BUILTIN_IDENTITY_SYSTEMS",
    "from_environment",
    "settings_from_environment",
]
