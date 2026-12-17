# tests/user_app/test_keycloak_admin.py
"""The optional Keycloak Admin client used for account lifecycle changes."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from rhosocial.user_app.keycloak_admin import (
    KeycloakAdmin,
    KeycloakAdminConfig,
    KeycloakAdminError,
    SyncKeycloakAdmin,
)


class _Response:
    def __init__(self, status_code: int = 200, body: dict | None = None) -> None:
        self.status_code = status_code
        self._body = body or {}

    def json(self) -> dict:
        return self._body


class _Http:
    def __init__(self) -> None:
        self.token_calls: list[tuple[str, dict]] = []
        self.requests: list[tuple[str, str, dict]] = []

    async def post(self, url: str, data: dict) -> _Response:
        self.token_calls.append((url, data))
        return _Response(200, {"access_token": "admin-token"})

    async def request(self, method: str, url: str, **kwargs) -> _Response:
        self.requests.append((method, url, kwargs))
        return _Response(204)

    async def aclose(self) -> None:
        return None


class _SyncHttp:
    """The synchronous twin of :class:`_Http`."""

    def __init__(self, token_status: int = 200) -> None:
        self.token_status = token_status
        self.token_calls: list[tuple[str, dict]] = []
        self.requests: list[tuple[str, str, dict]] = []
        self.closed = False

    def post(self, url: str, data: dict) -> _Response:
        self.token_calls.append((url, data))
        return _Response(self.token_status, {"access_token": "admin-token"})

    def request(self, method: str, url: str, **kwargs) -> _Response:
        self.requests.append((method, url, kwargs))
        return _Response(204)

    def close(self) -> None:
        self.closed = True


def _config() -> KeycloakAdminConfig:
    return KeycloakAdminConfig(
        base_url="http://auth.example:8082",
        realm="rhosocial",
        client_id="user-app-admin",
        client_secret="secret",
    )


async def test_disable_sets_enabled_false_and_revokes_sessions() -> None:
    http = _Http()
    admin = KeycloakAdmin(_config(), http=http)

    await admin.disable_user("user-123")

    assert http.token_calls[0][1] == {
        "grant_type": "client_credentials",
        "client_id": "user-app-admin",
        "client_secret": "secret",
    }
    assert http.requests[0][0] == "PUT"
    assert http.requests[0][1].endswith("/users/user-123")
    assert http.requests[0][2]["json"] == {"enabled": False}
    assert http.requests[1][0] == "POST"
    assert http.requests[1][1].endswith("/users/user-123/logout")


async def test_enable_sets_enabled_true_without_revoking() -> None:
    http = _Http()
    admin = KeycloakAdmin(_config(), http=http)

    await admin.enable_user("user-123")

    assert http.requests == [
        (
            "PUT",
            "http://auth.example:8082/admin/realms/rhosocial/users/user-123",
            {
                "headers": {"Authorization": "Bearer admin-token"},
                "json": {"enabled": True},
            },
        )
    ]


async def test_a_failed_admin_call_raises() -> None:
    http = _Http()

    async def fail(method: str, url: str, **kwargs) -> _Response:
        return _Response(403)

    http.request = fail  # type: ignore[method-assign]
    admin = KeycloakAdmin(_config(), http=http)

    with pytest.raises(KeycloakAdminError, match="HTTP 403"):
        await admin.disable_user("user-123")


def test_config_can_be_derived_from_the_issuer() -> None:
    settings = SimpleNamespace(
        keycloak_admin_url="",
        keycloak_admin_realm="",
        keycloak_admin_client_id="user-app-admin",
        keycloak_admin_client_secret="secret",
        keycloak_admin_timeout=3.0,
        oidc_issuer="http://auth.example:8082/realms/rhosocial",
    )

    config = KeycloakAdminConfig.from_settings(settings)

    assert config is not None
    assert config.base_url == "http://auth.example:8082"
    assert config.realm == "rhosocial"
    assert config.timeout == 3.0


async def test_the_token_comes_from_the_auth_realm_not_the_target_realm() -> None:
    http = _Http()
    config = KeycloakAdminConfig(
        base_url="http://auth.example:8082",
        realm="rhosocial",
        auth_realm="master",
        client_id="user-app-admin",
        client_secret="secret",
    )

    await KeycloakAdmin(config, http=http).enable_user("user-123")

    assert http.token_calls[0][0] == (
        "http://auth.example:8082/realms/master/protocol/openid-connect/token"
    )
    assert http.requests[0][1] == (
        "http://auth.example:8082/admin/realms/rhosocial/users/user-123"
    )


async def test_an_admin_password_grant_replaces_the_client_secret() -> None:
    http = _Http()
    config = KeycloakAdminConfig(
        base_url="http://auth.example:8082",
        realm="rhosocial",
        auth_realm="master",
        client_id="admin-cli",
        username="operator",
        password="pw",
    )

    await KeycloakAdmin(config, http=http).disable_user("user-123")

    assert http.token_calls[0][1] == {
        "grant_type": "password",
        "client_id": "admin-cli",
        "username": "operator",
        "password": "pw",
    }


def test_the_sync_client_sends_the_same_requests() -> None:
    http = _SyncHttp()
    admin = SyncKeycloakAdmin(_config(), http=http)

    admin.disable_user("user-123")
    admin.close()

    assert http.token_calls[0][1] == {
        "grant_type": "client_credentials",
        "client_id": "user-app-admin",
        "client_secret": "secret",
    }
    assert http.requests[0][0] == "PUT"
    assert http.requests[0][1] == (
        "http://auth.example:8082/admin/realms/rhosocial/users/user-123"
    )
    assert http.requests[0][2]["json"] == {"enabled": False}
    assert http.requests[1][0] == "POST"
    assert http.closed is True


def test_the_sync_client_reports_a_failed_token() -> None:
    http = _SyncHttp(token_status=500)

    with pytest.raises(KeycloakAdminError):
        SyncKeycloakAdmin(_config(), http=http).enable_user("user-123")
