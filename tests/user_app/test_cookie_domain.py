# tests/user_app/test_cookie_domain.py
"""A console on another host needs the session cookie to span the site."""

from __future__ import annotations

from fastapi.testclient import TestClient

from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app


def _settings(domain: str) -> Settings:
    return Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        session_secret="cookie-domain-secret",
        session_cookie="ut_session",
        cookie_domain=domain,
        session_secure=False,
    )


def test_the_locale_cookie_carries_the_configured_domain() -> None:
    app = create_web_app(_settings(".example.com"), configure_models=False)

    with TestClient(app, base_url="https://testserver") as client:
        page = client.get("/locale/fr", follow_redirects=False)

    assert "domain=.example.com" in page.headers["set-cookie"].lower()


def test_without_a_configured_domain_the_cookie_stays_host_only() -> None:
    app = create_web_app(_settings(""), configure_models=False)

    with TestClient(app, base_url="https://testserver") as client:
        page = client.get("/locale/fr", follow_redirects=False)

    assert "domain=" not in page.headers["set-cookie"].lower()
