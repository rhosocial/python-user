# tests/user_app/test_security_headers.py
"""The enforced CSP and the markup that keeps it satisfiable.

The policy allows no inline script, so the shell must carry no ``on*``
attribute; the language switcher therefore listens through ``app.js``. Both
facts are asserted statically here, against the shipped files, plus once over
HTTP so a middleware regression cannot hide behind the template check.
"""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from rhosocial.user.app.local.security_headers import SecurityHeaders
from rhosocial.user.app.local.settings import Settings
from rhosocial.user.app.local.web import STATIC_DIR, TEMPLATES_DIR, create_web_app

#: Spelled out rather than imported so the test pins the wire name itself.
CSP_HEADER = "content-security-policy"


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


def test_the_policy_is_strict_and_first_party() -> None:
    policy = SecurityHeaders.CSP
    assert "script-src 'self'" in policy
    assert "'unsafe-inline'" not in policy
    # The redirect and every form stay on this origin; do not narrow this to
    # a fixed host.
    assert "form-action 'self'" in policy
    assert "frame-ancestors 'none'" in policy


def test_the_shell_carries_no_inline_event_handler() -> None:
    template = (TEMPLATES_DIR / "base.html").read_text(encoding="utf-8")
    assert not re.search(r"\son[a-z]+\s*=", template, re.IGNORECASE)
    assert re.search(r"<select\b[^>]*\sdata-locale-switch\b", template)


def test_htmx_does_not_inject_an_inline_style() -> None:
    """The policy forbids inline styles, so htmx's indicator styles stay off."""
    template = (TEMPLATES_DIR / "base.html").read_text(encoding="utf-8")
    assert "htmx-config" in template
    assert "includeIndicatorStyles" in template


def test_the_script_handles_the_locale_switcher() -> None:
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "data-locale-switch" in script
    assert "window.location.assign" in script


def test_a_response_carries_the_policy() -> None:
    # A method error renders the error page without touching the database,
    # so this check needs no fixture beyond the zero-argument factory.
    with _client() as client:
        page = client.get("/auth/logout")

    assert page.status_code == 405
    assert page.headers[CSP_HEADER] == SecurityHeaders.CSP
    assert "script-src 'self'" in page.headers[CSP_HEADER]


def test_the_rendered_shell_declares_the_switch_and_no_inline_handler() -> None:
    with _client() as client:
        page = client.get("/auth/logout")

    assert "data-locale-switch" in page.text
    assert not re.search(r"\son[a-z]+\s*=", page.text, re.IGNORECASE)
