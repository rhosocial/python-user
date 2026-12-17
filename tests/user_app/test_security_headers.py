# tests/user_app/test_security_headers.py
"""The report-only CSP and the markup that keeps it satisfiable.

The policy allows no inline script, so the shell must carry no ``on*``
attribute; the language switcher therefore listens through ``app.js``. Both
facts are asserted statically here, against the shipped files, plus once over
HTTP so a middleware regression cannot hide behind the template check.
"""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from rhosocial.user_app.security_headers import SecurityHeaders
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import STATIC_DIR, TEMPLATES_DIR, create_web_app

#: Spelled out rather than imported so the test pins the wire name itself.
CSP_HEADER = "content-security-policy-report-only"


def _settings() -> Settings:
    return Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        session_secret="security-headers-secret",
        session_cookie="ut_session",
        session_secure=False,
    )


def _client() -> TestClient:
    app = create_web_app(_settings(), configure_models=False)
    return TestClient(app, base_url="https://testserver")


def test_the_policy_is_report_only_and_first_party() -> None:
    policy = SecurityHeaders.CSP_REPORT_ONLY
    assert "script-src 'self'" in policy
    assert "'unsafe-inline'" not in policy
    # The OIDC redirect is a navigation; do not narrow this to a fixed host.
    assert "form-action 'self'" in policy
    assert "frame-ancestors 'none'" in policy


def test_the_shell_carries_no_inline_event_handler() -> None:
    template = (TEMPLATES_DIR / "base.html").read_text(encoding="utf-8")
    assert not re.search(r"\son[a-z]+\s*=", template, re.IGNORECASE)
    assert re.search(r"<select\b[^>]*\sdata-locale-switch\b", template)


def test_the_script_handles_the_locale_switcher() -> None:
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "data-locale-switch" in script
    assert "window.location.assign" in script


def test_a_response_carries_the_report_only_policy() -> None:
    # An expired sign-in renders the error page without touching the database,
    # so this check needs no fixture beyond the zero-argument factory.
    with _client() as client:
        page = client.get("/auth/callback?code=code&state=stale")

    assert page.status_code == 400
    assert page.headers[CSP_HEADER] == SecurityHeaders.CSP_REPORT_ONLY
    assert "script-src 'self'" in page.headers[CSP_HEADER]


def test_the_rendered_shell_declares_the_switch_and_no_inline_handler() -> None:
    with _client() as client:
        page = client.get("/auth/callback?code=code&state=stale")

    assert "data-locale-switch" in page.text
    assert not re.search(r"\son[a-z]+\s*=", page.text, re.IGNORECASE)
