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

Every variable is ``<BRAND>_USER_<FIELD>``, composed from one ``APP_BRAND``
read (default ``RHOSOCIAL``) by
:class:`rhosocial.user_app.settings.EnvironmentNames`; the pre-brand
``USER_<FIELD>`` spelling is accepted as a one-release alias.
"""

from __future__ import annotations

from typing import Any, Optional, Tuple
from urllib.parse import urlsplit

from rhosocial.agentplane.application.async_ import AsyncApplication

from .app import build_application
from .settings import EnvironmentNames, Settings


def _trusted_domains(names: EnvironmentNames) -> Tuple[str, ...]:
    """Hosts a shell may build absolute links for.

    ``*_TRUSTED_DOMAINS`` (comma separated) wins; otherwise the host of
    ``*_PUBLIC_URL`` is used, which is what the stack sets.
    """
    configured = names.read("TRUSTED_DOMAINS").strip()
    if configured:
        return tuple(part.strip() for part in configured.split(",") if part.strip())
    public = names.read("PUBLIC_URL").strip()
    host = urlsplit(public).netloc if public else ""
    return (host,) if host else ()


def _scopes(names: EnvironmentNames) -> Tuple[str, ...]:
    configured = names.read("OIDC_SCOPES").strip()
    if configured:
        return tuple(part.strip() for part in configured.split(",") if part.strip())
    return ("openid", "profile", "email")


def _bool_env(names: EnvironmentNames, field: str, default: bool) -> bool:
    raw = names.read(field).strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _connection_from_env(names: Optional[EnvironmentNames] = None) -> Any:
    """The database selector: ``*_CONNECTION`` or the ``*_DB_*`` block.

    The stack cannot pass a Python object through compose, so it publishes the
    PostgreSQL coordinates. With no coordinates the application gets ``None``
    and fails at startup with the missing-connection message.
    """
    names = names or EnvironmentNames.from_environment()
    configured = names.read("CONNECTION") or None
    if configured:
        return configured
    host = names.read("DB_HOST").strip()
    if not host:
        return None
    from rhosocial.activerecord.backend.impl.postgres.config import (
        PostgresConnectionConfig,
    )

    return PostgresConnectionConfig(
        host=host,
        port=int(names.read("DB_PORT", "5432")),
        database=names.read("DB_NAME", "user"),
        username=names.read("DB_USER", "user_app"),
        password=names.read("DB_PASSWORD", ""),
        sslmode=names.read("DB_SSLMODE", "disable"),
    )


def settings_from_environment() -> Settings:
    """Read the deployment environment into :class:`Settings`.

    One ``APP_BRAND`` read composes every ``<BRAND>_USER_<FIELD>`` name; the
    defaults below are what an unbranded (``RHOSOCIAL``) deployment gets.
    """
    names = EnvironmentNames.from_environment()
    return Settings(
        connection=_connection_from_env(names),
        bearer_token=names.read("STATIC_BEARER"),
        trusted_domains=_trusted_domains(names),
        oidc_issuer=names.read("OIDC_ISSUER").strip(),
        oidc_client_id=names.read("OIDC_CLIENT_ID").strip(),
        oidc_client_secret=names.read("OIDC_CLIENT_SECRET"),
        oidc_redirect_uri=names.read("OIDC_REDIRECT_URI").strip(),
        oidc_scopes=_scopes(names),
        step_up_acr=names.read("STEP_UP_ACR").strip(),
        keycloak_admin_url=names.read("KEYCLOAK_ADMIN_URL").strip(),
        keycloak_admin_realm=names.read("KEYCLOAK_ADMIN_REALM", "rhosocial").strip(),
        keycloak_admin_auth_realm=names.read("KEYCLOAK_ADMIN_AUTH_REALM").strip(),
        keycloak_admin_client_id=names.read("KEYCLOAK_ADMIN_CLIENT_ID").strip(),
        keycloak_admin_client_secret=names.read("KEYCLOAK_ADMIN_CLIENT_SECRET"),
        keycloak_admin_username=names.read("KEYCLOAK_ADMIN_USERNAME").strip(),
        keycloak_admin_password=names.read("KEYCLOAK_ADMIN_PASSWORD"),
        keycloak_admin_timeout=float(names.read("KEYCLOAK_ADMIN_TIMEOUT", "5")),
        tracker_sync_url=names.read("TRACKER_SYNC_URL").strip(),
        tracker_sync_token=names.read("TRACKER_SYNC_TOKEN").strip(),
        tracker_sync_timeout=float(names.read("TRACKER_SYNC_TIMEOUT", "5")),
        bootstrap_admin_sub=names.read("BOOTSTRAP_ADMIN_SUB").strip(),
        bootstrap_admin_email=names.read("BOOTSTRAP_ADMIN_EMAIL").strip(),
        session_secret=names.read("SESSION_SECRET"),
        session_cookie=names.read("SESSION_COOKIE", "RHOSOCIAL_SESSION"),
        access_cookie=names.read("ACCESS_COOKIE", "RHOSOCIAL_ACCESS"),
        csrf_cookie=names.read("CSRF_COOKIE", "csrf_token"),
        cookie_domain=names.read("COOKIE_DOMAIN"),
        locale_mode=names.read("LOCALE_MODE", "auto"),
        locale=names.read("LOCALE", "en"),
        locales_extra=names.read("LOCALES_EXTRA"),
        session_secure=_bool_env(names, "SESSION_SECURE", True),
        session_ttl_seconds=int(names.read("SESSION_TTL_SECONDS", "3600")),
        login_mode=names.read("LOGIN_MODE", "oidc").strip().lower(),
    )


def from_environment() -> AsyncApplication:
    """Build the default REST/CLI application from ``<BRAND>_USER_*``."""
    return build_application(settings_from_environment())


__all__ = ["from_environment", "settings_from_environment"]
