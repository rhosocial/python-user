# tests/user_app/test_oidc.py
"""The OIDC client's pure parts: PKCE, the authorization URL, token exchange."""

from __future__ import annotations

import pytest

from rhosocial.user_app.oidc import (
    KeycloakOidcClient,
    LoginResult,
    OidcConfig,
    OidcError,
    code_challenge,
)

VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

DISCOVERY = {
    "authorization_endpoint": "https://auth.example/realms/main/protocol/openid-connect/auth",
    "token_endpoint": "https://auth.example/realms/main/protocol/openid-connect/token",
    "end_session_endpoint": "https://auth.example/realms/main/protocol/openid-connect/logout",
}


class _Response:
    def __init__(self, status_code: int, body: dict) -> None:
        self.status_code = status_code
        self._body = body

    def json(self) -> dict:
        return self._body


class _Http:
    def __init__(self, token_status: int = 200, token_body: dict | None = None) -> None:
        self.token_status = token_status
        self.token_body = token_body or {}
        self.posts: list[tuple[str, dict]] = []

    async def get(self, url: str) -> _Response:
        assert url.endswith("/.well-known/openid-configuration")
        return _Response(200, DISCOVERY)

    async def post(self, url: str, data: dict | None = None) -> _Response:
        self.posts.append((url, dict(data or {})))
        return _Response(self.token_status, self.token_body)


def _config(**overrides) -> OidcConfig:
    values = {
        "issuer": "https://auth.example/realms/main",
        "client_id": "user_app",
        "redirect_uri": "https://app.example/auth/callback",
    }
    values.update(overrides)
    return OidcConfig(**values)


def test_pkce_challenge_matches_the_rfc_vector() -> None:
    assert code_challenge(VERIFIER) == CHALLENGE


def test_config_requires_issuer_and_client() -> None:
    with pytest.raises(ValueError):
        OidcConfig(issuer="", client_id="x")
    with pytest.raises(ValueError):
        OidcConfig(issuer="https://auth.example", client_id="")


async def test_authorization_url_carries_the_flow_parameters() -> None:
    client = KeycloakOidcClient(_config(), http=_Http())
    url = await client.authorization_url(
        state="st", nonce="no", code_verifier=VERIFIER, ui_locales="zh-CN"
    )

    assert url.startswith(DISCOVERY["authorization_endpoint"])
    for part in (
        "response_type=code",
        "client_id=user_app",
        "state=st",
        "nonce=no",
        f"code_challenge={CHALLENGE}",
        "code_challenge_method=S256",
        "ui_locales=zh-CN",
    ):
        assert part in url


async def test_authorization_url_omits_ui_locales_when_unknown() -> None:
    client = KeycloakOidcClient(_config(), http=_Http())
    url = await client.authorization_url(state="st", nonce="no", code_verifier=VERIFIER)

    assert "ui_locales" not in url


async def test_exchange_posts_the_verifier_and_verifies_the_id_token() -> None:
    http = _Http(
        200,
        {
            "id_token": "header.payload.signature",
            "access_token": "access",
            "token_type": "Bearer",
        },
    )
    claims = {"sub": "alice", "nonce": "no"}

    async def verify(token: str) -> dict:
        assert token == "header.payload.signature"
        return claims

    client = KeycloakOidcClient(_config(), http=http, verify_id_token=verify)
    result = await client.exchange(code="abc", code_verifier=VERIFIER)

    assert isinstance(result, LoginResult)
    assert result.subject == "alice"
    assert result.claims == claims
    assert result.access_token == "access"
    url, form = http.posts[0]
    assert url == DISCOVERY["token_endpoint"]
    assert form["grant_type"] == "authorization_code"
    assert form["code"] == "abc"
    assert form["code_verifier"] == VERIFIER
    assert "client_secret" not in form


async def test_exchange_reports_a_refused_token() -> None:
    client = KeycloakOidcClient(_config(), http=_Http(400, {"error": "invalid_grant"}))
    with pytest.raises(OidcError, match="HTTP 400"):
        await client.exchange(code="abc", code_verifier=VERIFIER)


async def test_confidential_client_sends_its_secret() -> None:
    http = _Http(200, {"id_token": "t", "access_token": "a"})

    async def verify(token: str) -> dict:
        return {"sub": "alice", "nonce": "no"}

    client = KeycloakOidcClient(
        _config(client_secret="secret"), http=http, verify_id_token=verify
    )
    await client.exchange(code="abc", code_verifier=VERIFIER)
    assert http.posts[0][1]["client_secret"] == "secret"


async def test_refresh_posts_the_grant_and_returns_rotated_tokens() -> None:
    http = _Http(
        200,
        {
            "id_token": "new.id.token",
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_in": 300,
        },
    )

    async def verify(token: str) -> dict:
        assert token == "new.id.token"
        return {"sub": "alice"}

    client = KeycloakOidcClient(_config(), http=http, verify_id_token=verify)
    tokens = await client.refresh("old-refresh")

    assert tokens.access_token == "new-access"
    assert tokens.refresh_token == "new-refresh"
    assert tokens.subject == "alice"
    assert tokens.expires_in == 300
    assert http.posts[0][1] == {
        "grant_type": "refresh_token",
        "refresh_token": "old-refresh",
        "client_id": "user_app",
    }


async def test_end_session_url_comes_from_discovery() -> None:
    client = KeycloakOidcClient(_config(), http=_Http())
    assert await client.end_session_url() == DISCOVERY["end_session_endpoint"]
