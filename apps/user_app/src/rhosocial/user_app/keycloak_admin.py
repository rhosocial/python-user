# apps/user_app/src/rhosocial/user_app/keycloak_admin.py
"""Optional Keycloak Admin API client for account lifecycle changes.

The application is the resource server, not the identity provider. Disabling a
local account is not enough: the same person can still receive a valid access
token from Keycloak until the current token expires. When an admin client is
configured, lifecycle changes are applied to Keycloak first:

- ``enabled=false`` prevents new logins and token refreshes;
- ``/users/{id}/logout`` revokes the user's active Keycloak sessions.

The client uses the client-credentials grant of a confidential service
account. It is optional so local-only deployments and tests keep working.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from rhosocial.user.identity.federation import (
    PROVIDER_KEYCLOAK,
    AsyncExternalIdentity,
    ExternalIdentity,
)

logger = logging.getLogger(__name__)


class KeycloakAdminError(RuntimeError):
    """The admin operation could not be completed; the local change must fail."""


@dataclass(frozen=True)
class KeycloakAdminConfig:
    """Credentials and endpoint for the Keycloak Admin API."""

    base_url: str
    realm: str = "rhosocial"
    #: Realm that hosts the service account; master for the admin API in Keycloak.
    auth_realm: str = ""
    client_id: str = ""
    client_secret: str = ""
    username: str = ""
    password: str = ""
    timeout: float = 5.0

    @property
    def token_url(self) -> str:
        """Where the service account signs in."""
        realm = self.auth_realm or self.realm
        return f"{self.base_url}/realms/{realm}/protocol/openid-connect/token"

    @property
    def token_form(self) -> dict[str, str]:
        """The grant: the service account secret, or an operator password."""
        if self.username and self.password:
            return {
                "grant_type": "password",
                "client_id": self.client_id or "admin-cli",
                "username": self.username,
                "password": self.password,
            }
        return {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }

    @classmethod
    def from_settings(cls, settings: Any) -> Optional["KeycloakAdminConfig"]:
        """Build a config from application settings, deriving the issuer parts."""
        base = str(getattr(settings, "keycloak_admin_url", "") or "").strip()
        realm = str(getattr(settings, "keycloak_admin_realm", "") or "").strip()
        auth_realm = str(
            getattr(settings, "keycloak_admin_auth_realm", "") or ""
        ).strip()
        issuer = str(getattr(settings, "oidc_issuer", "") or "").strip()
        if issuer and (not base or not realm):
            parsed = urlsplit(issuer)
            prefix, _, suffix = parsed.path.partition("/realms/")
            if suffix:
                base = base or f"{parsed.scheme}://{parsed.netloc}{prefix}"
                realm = realm or suffix.split("/", 1)[0]
        client_id = str(getattr(settings, "keycloak_admin_client_id", "") or "").strip()
        username = str(getattr(settings, "keycloak_admin_username", "") or "").strip()
        password = str(getattr(settings, "keycloak_admin_password", "") or "")
        client_secret = str(getattr(settings, "keycloak_admin_client_secret", "") or "")
        if not base or not realm or not client_id:
            return None
        if not client_secret and not (username and password):
            return None
        return cls(
            base_url=base.rstrip("/"),
            realm=realm,
            auth_realm=auth_realm or realm,
            client_id=client_id,
            client_secret=client_secret,
            username=username,
            password=password,
            timeout=float(getattr(settings, "keycloak_admin_timeout", 5.0)),
        )

    @classmethod
    def from_environment(cls) -> Optional["KeycloakAdminConfig"]:
        """Build a config from ``USER_KEYCLOAK_ADMIN_*`` or the OIDC issuer."""
        issuer = os.environ.get("USER_OIDC_ISSUER", "").strip()
        base = os.environ.get("USER_KEYCLOAK_ADMIN_URL", "").strip()
        realm = os.environ.get("USER_KEYCLOAK_ADMIN_REALM", "").strip()
        auth_realm = os.environ.get("USER_KEYCLOAK_ADMIN_AUTH_REALM", "").strip()
        if issuer and (not base or not realm):
            parsed = urlsplit(issuer)
            prefix, _, suffix = parsed.path.partition("/realms/")
            if suffix:
                base = base or f"{parsed.scheme}://{parsed.netloc}{prefix}"
                realm = realm or suffix.split("/", 1)[0]
        client_id = os.environ.get("USER_KEYCLOAK_ADMIN_CLIENT_ID", "").strip()
        username = os.environ.get("USER_KEYCLOAK_ADMIN_USERNAME", "").strip()
        password = os.environ.get("USER_KEYCLOAK_ADMIN_PASSWORD", "")
        client_secret = os.environ.get("USER_KEYCLOAK_ADMIN_CLIENT_SECRET", "")
        if not base or not realm or not client_id:
            return None
        if not client_secret and not (username and password):
            return None
        return cls(
            base_url=base.rstrip("/"),
            realm=realm,
            auth_realm=auth_realm or realm,
            client_id=client_id,
            client_secret=client_secret,
            username=username,
            password=password,
            timeout=float(os.environ.get("USER_KEYCLOAK_ADMIN_TIMEOUT", "5")),
        )


class KeycloakAdmin:
    """Small, explicit subset of the Admin API used by the application."""

    def __init__(self, config: KeycloakAdminConfig, http: Any = None) -> None:
        self.config = config
        self._http = http or httpx.AsyncClient(timeout=config.timeout)

    async def _token(self) -> str:
        response = await self._http.post(
            self.config.token_url, data=self.config.token_form
        )
        if response.status_code != 200:
            raise KeycloakAdminError(
                f"Keycloak service account token failed: HTTP {response.status_code}"
            )
        token = str(response.json().get("access_token") or "")
        if not token:
            raise KeycloakAdminError("Keycloak service account token is empty")
        return token

    async def _admin(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        token = await self._token()
        url = f"{self.config.base_url}/admin/realms/{self.config.realm}{path}"
        response = await self._http.request(
            method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs
        )
        if response.status_code >= 400:
            raise KeycloakAdminError(
                f"Keycloak admin {method} {path} failed: HTTP {response.status_code}"
            )
        return response

    async def set_enabled(self, subject: str, enabled: bool) -> None:
        await self._admin("PUT", f"/users/{subject}", json={"enabled": enabled})

    async def logout_sessions(self, subject: str) -> None:
        await self._admin("POST", f"/users/{subject}/logout")

    async def disable_user(self, subject: str) -> None:
        await self.set_enabled(subject, False)
        await self.logout_sessions(subject)

    async def enable_user(self, subject: str) -> None:
        await self.set_enabled(subject, True)

    async def aclose(self) -> None:
        close = getattr(self._http, "aclose", None)
        if close is not None:
            await close()


class SyncKeycloakAdmin:
    """The synchronous twin, used by the command line.

    It speaks to the same endpoints with an ordinary ``httpx.Client``; the two
    tracks never call each other, so a command line run needs no event loop.
    """

    def __init__(self, config: KeycloakAdminConfig, http: Any = None) -> None:
        self.config = config
        self._http = http or httpx.Client(timeout=config.timeout)

    def _token(self) -> str:
        response = self._http.post(self.config.token_url, data=self.config.token_form)
        if response.status_code != 200:
            raise KeycloakAdminError(
                f"Keycloak service account token failed: HTTP {response.status_code}"
            )
        token = str(response.json().get("access_token") or "")
        if not token:
            raise KeycloakAdminError("Keycloak service account token is empty")
        return token

    def _admin(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        token = self._token()
        url = f"{self.config.base_url}/admin/realms/{self.config.realm}{path}"
        response = self._http.request(
            method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs
        )
        if response.status_code >= 400:
            raise KeycloakAdminError(
                f"Keycloak admin {method} {path} failed: HTTP {response.status_code}"
            )
        return response

    def set_enabled(self, subject: str, enabled: bool) -> None:
        self._admin("PUT", f"/users/{subject}", json={"enabled": enabled})

    def logout_sessions(self, subject: str) -> None:
        self._admin("POST", f"/users/{subject}/logout")

    def disable_user(self, subject: str) -> None:
        self.set_enabled(subject, False)
        self.logout_sessions(subject)

    def enable_user(self, subject: str) -> None:
        self.set_enabled(subject, True)

    def close(self) -> None:
        close = getattr(self._http, "close", None)
        if close is not None:
            close()


_ADMIN: Optional[KeycloakAdmin] = None


def configure_keycloak_admin(config: Optional[KeycloakAdminConfig]) -> None:
    """Install or clear the process-wide admin client."""
    global _ADMIN
    _ADMIN = KeycloakAdmin(config) if config is not None else None


def configured_keycloak_admin() -> Optional[KeycloakAdmin]:
    """The configured client, or one built from the environment."""
    if _ADMIN is not None:
        return _ADMIN
    config = KeycloakAdminConfig.from_environment()
    return KeycloakAdmin(config) if config is not None else None


async def _subject_for_user_async(user_id: int) -> Optional[str]:
    rows = await (
        AsyncExternalIdentity.query()
        .where(AsyncExternalIdentity.c.user_id == user_id)
        .where(AsyncExternalIdentity.c.provider == PROVIDER_KEYCLOAK)
        .all()
    )
    return rows[0].subject if rows else None


def _subject_for_user_sync(user_id: int) -> Optional[str]:
    rows = (
        ExternalIdentity.query()
        .where(ExternalIdentity.c.user_id == user_id)
        .where(ExternalIdentity.c.provider == PROVIDER_KEYCLOAK)
        .all()
    )
    return rows[0].subject if rows else None


async def apply_enabled_async(user_id: int, enabled: bool) -> bool:
    """Apply a lifecycle change to Keycloak; returns False when not linked."""
    subject = await _subject_for_user_async(user_id)
    if subject is None:
        return False
    admin = configured_keycloak_admin()
    if admin is None:
        logger.warning(
            "Keycloak admin is not configured; local-only change for user %s",
            user_id,
        )
        return False
    if enabled:
        await admin.enable_user(subject)
    else:
        await admin.disable_user(subject)
    return True


def apply_enabled_sync(user_id: int, enabled: bool) -> bool:
    """Synchronous counterpart used by the CLI."""
    subject = _subject_for_user_sync(user_id)
    if subject is None:
        return False
    config = KeycloakAdminConfig.from_environment()
    if config is None:
        logger.warning(
            "Keycloak admin is not configured; local-only change for user %s",
            user_id,
        )
        return False

    admin = SyncKeycloakAdmin(config)
    try:
        if enabled:
            admin.enable_user(subject)
        else:
            admin.disable_user(subject)
    finally:
        admin.close()
    return True


__all__ = [
    "KeycloakAdmin",
    "SyncKeycloakAdmin",
    "KeycloakAdminConfig",
    "KeycloakAdminError",
    "apply_enabled_async",
    "apply_enabled_sync",
    "configure_keycloak_admin",
    "configured_keycloak_admin",
]
