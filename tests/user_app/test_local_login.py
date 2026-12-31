# tests/user_app/test_local_login.py
"""The shipped application mounts the library's standalone sign-in surface.

No PostgreSQL here: the username lookup, the credential check and the account
state are the three seams the surface calls, and each test replaces them.  What
is exercised for real is the mounted router (the library's), the CSRF handshake,
the signed cookie and the verifier other services import.
"""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from rhosocial.agentplane.security.csrf.base import CsrfConfig
from rhosocial.user.identity.session import (
    AccountState,
    LocalSessionCodec,
    LocalSessionVerifier,
    SessionCodec,
)
from rhosocial.user.identity.web import LocalLoginSurface
from rhosocial.user.models.identity import password as password_module
from rhosocial.user.identity import session as session_module
from rhosocial.user_app import web as web_module
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app

SECRET = "local-session-secret"
COOKIE = "ut_session"
USER_ID = 7
EPOCH = 3

#: One field label per catalogue, so a missing translation cannot pass.
USERNAME_LABELS = {
    "en": "Username",
    "zh_CN": "用户名",
    "ar": "اسم المستخدم",
    "fr": "Nom d’utilisateur",
    "ru": "Имя пользователя",
    "es": "Nombre de usuario",
}

#: The template the surface ships; the application must not carry a second one.
APP_PACKAGE = Path(web_module.__file__).resolve().parent


def _settings(**overrides) -> Settings:
    base = Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        session_secret=SECRET,
        session_cookie=COOKIE,
        session_secure=False,
        login_mode="local",
    )
    return replace(base, **overrides)


class AccountStub:
    """The three database seams of the local sign-in."""

    def __init__(self, *, user_id: int = USER_ID, epoch: int = EPOCH,
                 status: str = "active", password_ok: bool = True) -> None:
        self.user_id = user_id
        self.epoch = epoch
        self.status = status
        self.password_ok = password_ok
        self.lookups: list[str] = []
        self.checks: list[str] = []

    async def find_user(self, username: str):
        self.lookups.append(username)
        return SimpleNamespace(id=self.user_id, session_epoch=self.epoch)

    async def check_password(self, user, password: str) -> bool:
        self.checks.append(password)
        return self.password_ok

    def load(self, source, subject: str):
        """The account-state seam: what the row says right now."""
        if not subject.isdigit() or int(subject) != self.user_id:
            return None
        return AccountState(
            user_id=self.user_id, status=self.status, session_epoch=self.epoch
        )

    async def load_async(self, source, subject: str):
        return self.load(source, subject)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(web_module, "find_by_username_async", self.find_user)
        monkeypatch.setattr(password_module, "check_password_async", self.check_password)
        monkeypatch.setattr(
            session_module.AsyncUserAccountSource,
            "load",
            lambda source, subject: self.load_async(source, subject),
        )


def _client(monkeypatch, account: AccountStub, *, base_url: str = "http://testserver",
            **overrides) -> TestClient:
    account.install(monkeypatch)
    app = create_web_app(_settings(**overrides), configure_models=False)
    return TestClient(app, base_url=base_url)


def _sign_in(client: TestClient, *, username: str = "alice",
             password: str = "secret") -> object:
    """GET the form, then POST its token, exactly as a browser would."""
    form = client.get("/auth/login")
    assert form.status_code == 200
    token = client.cookies.get("csrf_token")
    assert token
    return client.post(
        "/auth/login",
        data={"username": username, "password": password, "csrf_token": token},
        follow_redirects=False,
    )


class FakeAccountSource:
    """A source whose row the test can move, like a password change does."""

    def __init__(self, *, status: str = "active", epoch: int = EPOCH) -> None:
        self.status = status
        self.epoch = epoch

    def load(self, subject: str):
        if not subject.isdigit() or int(subject) != USER_ID:
            return None
        return AccountState(user_id=USER_ID, status=self.status,
                            session_epoch=self.epoch)


class TestSharedSurface:
    """The application mounts the library router, it does not define one."""

    def test_the_app_holds_the_library_surface(self, monkeypatch) -> None:
        account = AccountStub()
        account.install(monkeypatch)
        app = create_web_app(_settings(), configure_models=False)

        surface = app.state.local_login
        assert isinstance(surface, LocalLoginSurface)

    def test_the_login_routes_belong_to_the_library_module(self, monkeypatch) -> None:
        account = AccountStub()
        account.install(monkeypatch)
        app = create_web_app(_settings(), configure_models=False)
        surface = app.state.local_login

        # ``include_router`` keeps the included router under ``original_router``;
        # the surface's own three routes are the ones that answer.
        included = [getattr(route, "original_router", None) for route in app.routes]
        assert surface.router in included
        mounted = {
            (route.path, method)
            for route in surface.router.routes
            for method in getattr(route, "methods", ()) or ()
        }
        assert ("/auth/login", "GET") in mounted
        assert ("/auth/login", "POST") in mounted
        assert ("/auth/logout", "POST") in mounted

    def test_the_application_ships_no_second_login_template(self) -> None:
        assert not (APP_PACKAGE / "templates" / "login.html").exists()

    def test_the_application_carries_no_credential_logic(self) -> None:
        """The form, the password check and the cookie belong to the surface."""
        source = (APP_PACKAGE / "web.py").read_text(encoding="utf-8")
        assert "include_router(local_surface.router)" in source
        assert "verify_secret(" not in source
        assert "check_password_async(" not in source


class TestLoginPage:
    def test_the_form_is_rendered_and_shares_the_design_system(
        self, monkeypatch
    ) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            page = client.get("/auth/login")

        assert page.status_code == 200
        assert 'action="/auth/login"' in page.text
        assert 'name="username"' in page.text
        assert 'name="password"' in page.text
        assert 'name="csrf_token"' in page.text
        assert "/static/webui/tokens.css" in page.text
        assert "/static/webui/base.css" in page.text
        assert "/static/app.css" in page.text
        # No inline script: the CSP can keep script-src at 'self'.
        assert "<script>" not in page.text
        # The shared mount is registered before "/static", so it serves.
        assert client.get("/static/webui/tokens.css").status_code == 200
        assert client.get("/static/webui/base.css").status_code == 200
        assert client.get("/static/app.css").status_code == 200

    @pytest.mark.parametrize("locale", ("en", "zh_CN", "ar", "fr", "ru", "es"))
    def test_every_language_renders_its_own_label(self, monkeypatch, locale) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            client.cookies.set("RHOSOCIAL_LOCALE", locale)
            page = client.get("/auth/login")

        assert page.status_code == 200
        assert USERNAME_LABELS[locale] in page.text
        expected_dir = "rtl" if locale == "ar" else "ltr"
        assert f'dir="{expected_dir}"' in page.text

    def test_the_switcher_lists_the_six_united_nations_languages(
        self, monkeypatch
    ) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            page = client.get("/auth/login")

        for name in ("English", "简体中文", "العربية", "Français", "Русский", "Español"):
            assert name in page.text


class TestSuccessfulSignIn:
    def test_login_sets_a_cookie_carrying_the_subject_and_the_epoch(
        self, monkeypatch
    ) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            response = _sign_in(client)
            token = client.cookies.get(COOKIE)

        assert response.status_code == 303
        assert response.headers["location"] == "/"
        session = LocalSessionCodec.decode(token, SECRET)
        assert session is not None
        assert session.subject == str(USER_ID)
        assert session.user_id == USER_ID
        assert session.session_epoch == EPOCH
        assert session.issued_at <= int(time.time())
        assert session.expires_at > session.issued_at

    def test_the_cookie_attributes_are_the_documented_ones(
        self, monkeypatch
    ) -> None:
        with _client(
            monkeypatch, AccountStub(), base_url="https://testserver",
            session_secure=True,
        ) as client:
            response = _sign_in(client)

        header = response.headers["set-cookie"].lower()
        assert header.startswith(COOKIE.lower() + "=")
        assert "httponly" in header
        assert "secure" in header
        assert "samesite=lax" in header
        assert "path=/" in header
        # Host-only: no Domain= is emitted.
        assert "domain=" not in header

    def test_a_successful_sign_in_rotates_the_csrf_token(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            page = client.get("/auth/login")
            assert page.status_code == 200
            before = client.cookies.get("csrf_token")
            token = before
            response = client.post(
                "/auth/login",
                data={"username": "alice", "password": "secret", "csrf_token": token},
                follow_redirects=False,
            )
            after = client.cookies.get("csrf_token")

        assert before and after and before != after
        rotated = [line for line in response.headers.get_list("set-cookie")
                   if line.lower().startswith("csrf_token=")]
        assert rotated and after in rotated[-1]


class TestRefusals:
    def test_a_wrong_password_is_a_stable_error_code(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub(password_ok=False)) as client:
            response = _sign_in(client, password="wrong")

        assert response.status_code == 401
        assert "auth.invalid_credentials" in response.text
        assert COOKIE not in response.headers.get("set-cookie", "")

    def test_an_unknown_username_gets_the_same_code(self, monkeypatch) -> None:
        account = AccountStub(password_ok=False)

        async def nobody(username: str):
            account.lookups.append(username)
            return None

        with _client(monkeypatch, account) as client:
            monkeypatch.setattr(web_module, "find_by_username_async", nobody)
            client.get("/auth/login")
            token = client.cookies.get("csrf_token")
            response = client.post(
                "/auth/login",
                data={"username": "ghost", "password": "x", "csrf_token": token},
                follow_redirects=False,
            )

        assert response.status_code == 401
        assert "auth.invalid_credentials" in response.text
        assert COOKIE not in response.headers.get("set-cookie", "")

    def test_a_disabled_account_is_refused(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub(status="disabled")) as client:
            response = _sign_in(client)

        assert response.status_code == 403
        assert "auth.user_disabled" in response.text
        assert COOKIE not in response.headers.get("set-cookie", "")

    def test_a_profile_less_account_is_refused(self, monkeypatch) -> None:
        """Profiles are required by default, so no row is no sign-in."""
        with _client(
            monkeypatch, AccountStub(status=session_module.NO_PROFILE_STATUS)
        ) as client:
            response = _sign_in(client)

        assert response.status_code == 403
        assert "auth.user_disabled" in response.text
        assert COOKIE not in response.headers.get("set-cookie", "")

    def test_the_post_requires_the_csrf_token(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            response = client.post(
                "/auth/login",
                data={"username": "alice", "password": "secret"},
                follow_redirects=False,
            )

        assert response.status_code == 403
        assert "auth.csrf_invalid" in response.text
        assert COOKIE not in response.headers.get("set-cookie", "")

    def test_a_csrf_cookie_without_the_form_field_is_refused(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            client.get("/auth/login")
            response = client.post(
                "/auth/login",
                data={"username": "alice", "password": "secret"},
                follow_redirects=False,
            )

        assert response.status_code == 403
        assert "auth.csrf_invalid" in response.text

    def test_password_login_is_refused_when_oidc_is_the_mode(self, monkeypatch) -> None:
        with _client(
            monkeypatch,
            AccountStub(),
            login_mode="oidc",
            oidc_issuer="https://auth.example/realms/main",
            oidc_client_id="user_app",
        ) as client:
            client.cookies.set("csrf_token", CsrfConfig(secure=False).issue())
            response = client.post(
                "/auth/login",
                data={"username": "alice", "password": "secret",
                      "csrf_token": client.cookies.get("csrf_token")},
                follow_redirects=False,
            )

        assert response.status_code == 400
        assert "auth.local_login_disabled" in response.text


class TestLogout:
    def test_logout_clears_the_session_cookie(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            _sign_in(client)
            token = client.cookies.get("csrf_token")
            response = client.post(
                "/auth/logout",
                data={"csrf_token": token},
                follow_redirects=False,
            )

        assert response.status_code == 303
        assert response.headers["location"] == "/auth/signed-out"
        cleared = response.headers.get("set-cookie", "").lower()
        assert COOKIE in cleared and "max-age=0" in cleared

    def test_logout_requires_the_csrf_token(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            _sign_in(client)
            response = client.post("/auth/logout", follow_redirects=False)

        assert response.status_code == 403
        assert "auth.csrf_invalid" in response.text

    def test_get_logout_is_not_a_route(self, monkeypatch) -> None:
        with _client(monkeypatch, AccountStub()) as client:
            assert client.get("/auth/logout").status_code == 405


class TestCookieVerifier:
    """The library verifier other services import."""

    def _token(self, epoch: int = EPOCH, ttl: int = 300, now: float = 1000.0) -> str:
        return LocalSessionCodec.encode(
            subject=str(USER_ID), session_epoch=epoch, secret=SECRET,
            ttl_seconds=ttl, now=now,
        )

    def test_a_valid_cookie_returns_the_subject(self) -> None:
        verifier = LocalSessionVerifier(SECRET, FakeAccountSource())
        session = verifier.verify(self._token(), now=1001)
        assert session is not None
        assert session.user_id == USER_ID
        assert session.session_epoch == EPOCH

    def test_a_tampered_cookie_is_refused(self) -> None:
        token = self._token()
        body, signature = token.rsplit(".", 1)
        verifier = LocalSessionVerifier(SECRET, FakeAccountSource())
        assert verifier.verify(f"{body}.{signature[:-1]}A", now=1001) is None
        assert verifier.verify(f"{body}x.{signature}", now=1001) is None

    def test_a_cookie_signed_with_another_secret_is_refused(self) -> None:
        verifier = LocalSessionVerifier("other-secret", FakeAccountSource())
        assert verifier.verify(self._token(), now=1001) is None

    def test_an_expired_cookie_is_refused(self) -> None:
        verifier = LocalSessionVerifier(SECRET, FakeAccountSource())
        assert verifier.verify(self._token(ttl=10), now=1011) is None

    def test_a_cookie_from_before_a_password_change_is_refused(self) -> None:
        source = FakeAccountSource(epoch=EPOCH)
        verifier = LocalSessionVerifier(SECRET, source)
        token = self._token(epoch=EPOCH)
        assert verifier.verify(token, now=1001) is not None

        source.epoch = EPOCH + 1  # set_password / set-password bumped the row
        assert verifier.verify(token, now=1001) is None

    def test_a_cookie_from_before_a_deactivation_is_refused(self) -> None:
        source = FakeAccountSource(status="active")
        verifier = LocalSessionVerifier(SECRET, source)
        token = self._token()
        assert verifier.verify(token, now=1001) is not None

        source.status = "disabled"
        assert verifier.verify(token, now=1001) is None

    def test_a_profile_less_account_refuses_its_cookie(self) -> None:
        verifier = LocalSessionVerifier(
            SECRET, FakeAccountSource(status=session_module.NO_PROFILE_STATUS)
        )
        assert verifier.verify(self._token(), now=1001) is None

    def test_an_unknown_account_is_refused(self) -> None:
        verifier = LocalSessionVerifier(SECRET, FakeAccountSource())
        wrong = LocalSessionCodec.encode(
            subject="999", session_epoch=EPOCH, secret=SECRET,
            ttl_seconds=300, now=1000,
        )
        assert verifier.verify(wrong, now=1001) is None

    def test_the_payload_is_only_the_four_documented_fields(self) -> None:
        payload = SessionCodec.unpack(self._token(), SECRET)
        assert payload is not None
        assert set(payload) == {
            "v", "sub", "issued_at", "expires_at", "session_epoch",
        }
        refusals = {
            "password", "name", "email", "csrf", "refresh_token", "access_exp",
        }
        assert refusals - set(payload) == refusals
