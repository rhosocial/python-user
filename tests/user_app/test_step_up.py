# tests/user_app/test_step_up.py
"""`/auth/step-up` forces a fresh authentication and asks for the ACR."""

from __future__ import annotations

from fastapi.testclient import TestClient

from rhosocial.user_app.session import encode_session
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app

SECRET = "step-up-secret"
COOKIE = "ut_session"


class _StubOidc:
    def __init__(self) -> None:
        self.kwargs: dict | None = None

    async def authorization_url(self, **kwargs) -> str:
        self.kwargs = kwargs
        return "https://auth.example/realms/main/protocol/openid-connect/auth?x=1"

    async def aclose(self) -> None:
        return None


def _settings(**overrides) -> Settings:
    values = {
        "connection": None,
        "bearer_token": "operator-key",
        "trusted_domains": ("testserver",),
        "session_secret": SECRET,
        "session_cookie": COOKIE,
        "session_secure": False,
        "oidc_issuer": "https://auth.example/realms/main",
        "oidc_client_id": "user_app",
        "oidc_redirect_uri": "https://testserver/auth/callback",
    }
    values.update(overrides)
    return Settings(**values)


def test_step_up_forces_a_fresh_authentication_and_names_the_acr() -> None:
    oidc = _StubOidc()
    app = create_web_app(
        _settings(step_up_acr="gold"), oidc_client=oidc, configure_models=False
    )
    with TestClient(app, base_url="https://testserver") as client:
        client.cookies.set(
            COOKIE,
            encode_session(subject="alice", secret=SECRET, ttl_seconds=300),
        )
        response = client.get(
            "/auth/step-up?next=/admin/users", follow_redirects=False
        )

    assert response.status_code == 303
    assert response.headers["location"].startswith("https://auth.example/")
    assert oidc.kwargs is not None
    assert oidc.kwargs["prompt"] == "login"
    assert oidc.kwargs["max_age"] == 0
    assert oidc.kwargs["acr_values"] == "gold"


def test_step_up_without_a_session_starts_a_login() -> None:
    app = create_web_app(
        _settings(), oidc_client=_StubOidc(), configure_models=False
    )
    with TestClient(app, base_url="https://testserver") as client:
        response = client.get("/auth/step-up?next=/admin/users", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"].startswith("/auth/login?next=")


def test_step_up_refuses_an_untrusted_return_target() -> None:
    oidc = _StubOidc()
    app = create_web_app(_settings(), oidc_client=oidc, configure_models=False)
    with TestClient(app, base_url="https://testserver") as client:
        client.cookies.set(
            COOKIE,
            encode_session(subject="alice", secret=SECRET, ttl_seconds=300),
        )
        response = client.get(
            "/auth/step-up?next=https://evil.example/x", follow_redirects=False
        )

    assert response.status_code == 303
    # The flow remembers "/" as its return target, not the attacker's host.
    assert "evil.example" not in response.headers.get("set-cookie", "")
