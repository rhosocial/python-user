# apps/user_app/src/rhosocial/user_app/serve.py
"""Zero-argument application factories for container entrypoints.

:func:`rhosocial.user_app.build_application` takes a :class:`Settings` object,
while ``agentplane-admin`` resolves ``--app module:attribute`` to a callable and
calls it with no arguments.  This module is that seam: it reads the deployment
environment and hands the result to the factory, so the image needs no bespoke
launcher.

    agentplane-admin --app rhosocial.user_app.serve:from_environment \
        runserver --host 0.0.0.0 --port 8000

:func:`rhosocial.user_app.web:from_environment` is the same seam for the web
app (REST + login + pages), served by uvicorn.

Only the deployment's own variables are read; nothing is defaulted that would
silently point at the wrong database or accept an empty credential.
"""

from __future__ import annotations

import os
from typing import Any, Tuple
from urllib.parse import urlsplit

from rhosocial.agentplane.application.async_ import AsyncApplication

from .app import build_application
from .settings import Settings


def _trusted_domains() -> Tuple[str, ...]:
    """Hosts a shell may build absolute links for.

    ``USER_TRUSTED_DOMAINS`` (comma separated) wins; otherwise the host of
    ``USER_PUBLIC_URL`` is used, which is what the stack sets.
    """
    configured = os.environ.get("USER_TRUSTED_DOMAINS", "")
    if configured:
        return tuple(part.strip() for part in configured.split(",") if part.strip())
    public = os.environ.get("USER_PUBLIC_URL", "").strip()
    host = urlsplit(public).netloc if public else ""
    return (host,) if host else ()


def _scopes() -> Tuple[str, ...]:
    configured = os.environ.get("USER_OIDC_SCOPES", "")
    if configured:
        return tuple(part.strip() for part in configured.split(",") if part.strip())
    return ("openid", "profile", "email")


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _connection_from_env() -> Any:
    """The database selector: ``USER_CONNECTION`` or the ``USER_DB_*`` block.

    The stack cannot pass a Python object through compose, so it publishes the
    PostgreSQL coordinates. With no coordinates the application gets ``None``
    and fails at startup with the missing-connection message.
    """
    configured = os.environ.get("USER_CONNECTION") or None
    if configured:
        return configured
    host = os.environ.get("USER_DB_HOST", "").strip()
    if not host:
        return None
    from rhosocial.activerecord.backend.impl.postgres.config import (
        PostgresConnectionConfig,
    )

    return PostgresConnectionConfig(
        host=host,
        port=int(os.environ.get("USER_DB_PORT", "5432")),
        database=os.environ.get("USER_DB_NAME", "user"),
        username=os.environ.get("USER_DB_USER", "user_app"),
        password=os.environ.get("USER_DB_PASSWORD", ""),
        sslmode=os.environ.get("USER_DB_SSLMODE", "disable"),
    )


def settings_from_environment() -> Settings:
    """Read the deployment environment into :class:`Settings`."""
    return Settings(
        connection=_connection_from_env(),
        bearer_token=os.environ.get("USER_STATIC_BEARER", ""),
        trusted_domains=_trusted_domains(),
        oidc_issuer=os.environ.get("USER_OIDC_ISSUER", "").strip(),
        oidc_client_id=os.environ.get("USER_OIDC_CLIENT_ID", "").strip(),
        oidc_client_secret=os.environ.get("USER_OIDC_CLIENT_SECRET", ""),
        oidc_redirect_uri=os.environ.get("USER_OIDC_REDIRECT_URI", "").strip(),
        oidc_scopes=_scopes(),
        step_up_acr=os.environ.get("USER_STEP_UP_ACR", "").strip(),
        keycloak_admin_url=os.environ.get("USER_KEYCLOAK_ADMIN_URL", "").strip(),
        keycloak_admin_realm=os.environ.get(
            "USER_KEYCLOAK_ADMIN_REALM", "rhosocial"
        ).strip(),
        keycloak_admin_auth_realm=os.environ.get(
            "USER_KEYCLOAK_ADMIN_AUTH_REALM", ""
        ).strip(),
        keycloak_admin_client_id=os.environ.get(
            "USER_KEYCLOAK_ADMIN_CLIENT_ID", ""
        ).strip(),
        keycloak_admin_client_secret=os.environ.get(
            "USER_KEYCLOAK_ADMIN_CLIENT_SECRET", ""
        ),
        keycloak_admin_username=os.environ.get(
            "USER_KEYCLOAK_ADMIN_USERNAME", ""
        ).strip(),
        keycloak_admin_password=os.environ.get("USER_KEYCLOAK_ADMIN_PASSWORD", ""),
        keycloak_admin_timeout=float(
            os.environ.get("USER_KEYCLOAK_ADMIN_TIMEOUT", "5")
        ),
        tracker_sync_url=os.environ.get("USER_TRACKER_SYNC_URL", "").strip(),
        tracker_sync_token=os.environ.get("USER_TRACKER_SYNC_TOKEN", "").strip(),
        tracker_sync_timeout=float(os.environ.get("USER_TRACKER_SYNC_TIMEOUT", "5")),
        bootstrap_admin_sub=os.environ.get("USER_BOOTSTRAP_ADMIN_SUB", "").strip(),
        bootstrap_admin_email=os.environ.get("USER_BOOTSTRAP_ADMIN_EMAIL", "").strip(),
        session_secret=os.environ.get("USER_SESSION_SECRET", ""),
        session_cookie=os.environ.get("USER_SESSION_COOKIE", "RHOSOCIAL_SESSION"),
        access_cookie=os.environ.get("USER_ACCESS_COOKIE", "RHOSOCIAL_ACCESS"),
        csrf_cookie=os.environ.get("USER_CSRF_COOKIE", "csrf_token"),
        cookie_domain=os.environ.get("USER_COOKIE_DOMAIN", ""),
        locale_mode=os.environ.get("USER_LOCALE_MODE", "auto"),
        locale=os.environ.get("USER_LOCALE", "en"),
        locales_extra=os.environ.get("USER_LOCALES_EXTRA", ""),
        session_secure=_bool_env("USER_SESSION_SECURE", True),
        session_ttl_seconds=int(os.environ.get("USER_SESSION_TTL_SECONDS", "3600")),
    )


def from_environment() -> AsyncApplication:
    """Build the default REST/CLI application from ``USER_*`` variables."""
    return build_application(settings_from_environment())


__all__ = ["from_environment", "settings_from_environment"]
