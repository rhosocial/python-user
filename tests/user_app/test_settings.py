# tests/user_app/test_settings.py
"""Environment names are branded by ``APP_BRAND`` (deploy rule 5).

Every variable the application reads is ``<BRAND>_USER_<FIELD>``: one read of
``APP_BRAND`` (default ``RHOSOCIAL``) composes the rest, and the pre-brand
``USER_<FIELD>`` spelling stays a one-release alias.  A deployment running
under ``APP_BRAND=ACME`` therefore supplies ``ACME_USER_SESSION_COOKIE``
without patching code, and an unbranded deployment keeps every default byte
for byte.
"""

from __future__ import annotations

import pytest

from rhosocial.user_app.serve import settings_from_environment
from rhosocial.user_app.settings import EnvironmentNames

#: Fields whose values these tests set, cleared of ambient configuration first.
ISOLATED_FIELDS = (
    "SESSION_COOKIE",
    "ACCESS_COOKIE",
    "CSRF_COOKIE",
    "SESSION_SECRET",
    "OIDC_ISSUER",
    "CONNECTION",
    "DB_HOST",
)

#: A non-default brand, so nothing passes by coincidence.
BRAND = "ACME"


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """No ambient value decides what these tests see."""
    branded = EnvironmentNames(BRAND)
    unbranded = EnvironmentNames()
    for field in ISOLATED_FIELDS:
        for name in (
            branded.key(field),
            unbranded.key(field),
            unbranded.legacy(field),
        ):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv(EnvironmentNames.BRAND_VARIABLE, raising=False)


class TestBrandComposition:
    def test_every_key_carries_the_brand(self) -> None:
        names = EnvironmentNames(BRAND)
        assert names.key("SESSION_COOKIE") == "ACME_USER_SESSION_COOKIE"
        assert names.key("DB_HOST") == "ACME_USER_DB_HOST"
        assert names.legacy("SESSION_COOKIE") == "USER_SESSION_COOKIE"

    def test_an_empty_brand_falls_back_to_the_default(self) -> None:
        names = EnvironmentNames("")
        assert names.brand == EnvironmentNames.DEFAULT_BRAND
        assert names.key("LOCALE") == "RHOSOCIAL_USER_LOCALE"


class TestBrandedSettingsEnvironment:
    def test_unbranded_defaults_are_unchanged(self) -> None:
        settings = settings_from_environment()
        assert settings.session_cookie == "RHOSOCIAL_SESSION"
        assert settings.access_cookie == "RHOSOCIAL_ACCESS"
        assert settings.csrf_cookie == "csrf_token"

    def test_a_brand_reads_its_own_session_cookie(self, monkeypatch) -> None:
        monkeypatch.setenv(EnvironmentNames.BRAND_VARIABLE, BRAND)
        monkeypatch.setenv("ACME_USER_SESSION_COOKIE", "acme_session")
        assert settings_from_environment().session_cookie == "acme_session"

    def test_other_fields_are_branded_too(self, monkeypatch) -> None:
        monkeypatch.setenv(EnvironmentNames.BRAND_VARIABLE, BRAND)
        monkeypatch.setenv("ACME_USER_OIDC_ISSUER", "https://acme.example/realms/main")
        monkeypatch.setenv("ACME_USER_SESSION_SECRET", "branded-secret")
        settings = settings_from_environment()
        assert settings.oidc_issuer == "https://acme.example/realms/main"
        assert settings.session_secret == "branded-secret"

    def test_the_old_name_stays_a_working_alias(self, monkeypatch) -> None:
        monkeypatch.setenv(EnvironmentNames.BRAND_VARIABLE, BRAND)
        monkeypatch.setenv("USER_SESSION_COOKIE", "legacy_session")
        assert settings_from_environment().session_cookie == "legacy_session"

    def test_the_branded_name_wins_over_the_alias(self, monkeypatch) -> None:
        monkeypatch.setenv(EnvironmentNames.BRAND_VARIABLE, BRAND)
        monkeypatch.setenv("USER_SESSION_COOKIE", "legacy_session")
        monkeypatch.setenv("ACME_USER_SESSION_COOKIE", "branded_session")
        assert settings_from_environment().session_cookie == "branded_session"

    def test_cookie_names_keep_the_shared_defaults_under_a_brand(
        self, monkeypatch
    ) -> None:
        """Sibling surfaces on one site must agree on the cookie names."""
        monkeypatch.setenv(EnvironmentNames.BRAND_VARIABLE, BRAND)
        settings = settings_from_environment()
        assert settings.session_cookie == "RHOSOCIAL_SESSION"
        assert settings.access_cookie == "RHOSOCIAL_ACCESS"
        assert settings.csrf_cookie == "csrf_token"
