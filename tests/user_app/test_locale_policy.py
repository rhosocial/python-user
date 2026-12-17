# tests/user_app/test_locale_policy.py
"""The locale policy as the app uses it: fixed mode, extras and direction."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "connection": None,
        "bearer_token": "operator-key",
        "trusted_domains": ("testserver",),
        "session_secret": "locale-policy-secret",
        "session_cookie": "ut_session",
        "session_secure": False,
    }
    values.update(overrides)
    return Settings(**values)


def _client(**overrides: object) -> TestClient:
    app = create_web_app(_settings(**overrides), configure_models=False)
    return TestClient(app, base_url="https://testserver")


def _error_page(client: TestClient) -> str:
    # An expired sign-in renders the shell without touching the database.
    return client.get("/auth/callback?code=code&state=stale").text


def test_fixed_mode_hides_the_switcher_and_the_route() -> None:
    with _client(locale_mode="fixed", locale="zh-CN") as client:
        page = _error_page(client)
        switched = client.get("/locale/fr", follow_redirects=False)

    assert 'lang="zh-CN"' in page
    assert "locale-switch__select" not in page
    assert switched.status_code == 404


def test_fixed_mode_ignores_a_stored_choice() -> None:
    with _client(locale_mode="fixed", locale="zh-CN") as client:
        client.cookies.set("RHOSOCIAL_LOCALE", "fr")
        page = _error_page(client)

    assert 'lang="zh-CN"' in page


def test_a_fixed_arabic_deployment_is_right_to_left() -> None:
    with _client(locale_mode="fixed", locale="ar") as client:
        page = _error_page(client)

    assert 'lang="ar"' in page
    assert 'dir="rtl"' in page


def test_auto_mode_still_negotiates() -> None:
    with _client() as client:
        page = client.get(
            "/auth/callback?code=code&state=stale",
            headers={"Accept-Language": "fr-FR"},
        ).text

    assert 'lang="fr"' in page
    assert "locale-switch__select" in page


def test_an_extra_catalogue_directory_is_offered(tmp_path: Path) -> None:
    messages = tmp_path / "de" / "LC_MESSAGES"
    messages.mkdir(parents=True)
    (messages / "messages.po").write_text("", encoding="utf-8")
    (tmp_path / "de" / "locale.json").write_text(
        '{"name": "Deutsch"}', encoding="utf-8"
    )

    with _client(locales_extra=str(tmp_path)) as client:
        page = _error_page(client)

    assert "Deutsch" in page
    assert 'value="/locale/de?' in page
