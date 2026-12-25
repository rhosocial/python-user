# tests/user_app/test_web_session.py
"""The signed session cookie and the login/callback routes (no real provider)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from rhosocial.agentplane.security.csrf.base import CsrfConfig
from rhosocial.user_app.oidc import LoginResult, RefreshedTokens
from rhosocial.user_app.serve import _connection_from_env
from rhosocial.user_app.session import (
    decode_flow,
    decode_session,
    encode_flow,
    encode_session,
)
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app
from rhosocial.user_app import web as web_module

SECRET = "test-session-secret"
COOKIE = "ut_session"


def _settings() -> Settings:
    return Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        oidc_issuer="https://auth.example/realms/main",
        oidc_client_id="user_app",
        oidc_redirect_uri="https://testserver/auth/callback",
        session_secret=SECRET,
        session_cookie=COOKIE,
        session_secure=False,
    )



def _stub_local_user(monkeypatch) -> None:
    """Make the session's external link resolve without a database."""
    from types import SimpleNamespace

    async def find_user(provider: str, subject: str):
        return SimpleNamespace(id=1)

    async def active_info(user):
        return SimpleNamespace(status="active")

    monkeypatch.setattr(
        web_module.federation, "find_user_by_external_identity_async", find_user
    )
    monkeypatch.setattr(web_module, "user_info_async", active_info)


def _stub_dashboard(monkeypatch) -> None:
    """Render the dashboard from fixed values instead of a database."""
    from types import SimpleNamespace

    async def preferences(user):
        return SimpleNamespace(locale="en", timezone="UTC", currency="USD")

    async def entries(user):
        return []

    async def nothing(user):
        return None

    monkeypatch.setattr(web_module, "ensure_preferences_async", preferences)
    monkeypatch.setattr(web_module, "list_user_identities_async", entries)
    monkeypatch.setattr(web_module, "get_contact_async", nothing)
    monkeypatch.setattr(web_module, "get_sensitive_async", nothing)
    monkeypatch.setattr(web_module, "list_social_accounts_async", entries)


class _FakeOidc:
    def __init__(self) -> None:
        self.nonce = ""
        self.exchanges: list[tuple[str, str]] = []
        self.closed = False

    async def authorization_url(
        self, *, state: str, nonce: str, code_verifier: str, **kwargs
    ) -> str:
        self.nonce = nonce
        return f"https://auth.example/login?state={state}&nonce={nonce}"

    async def exchange(self, *, code: str, code_verifier: str) -> LoginResult:
        self.exchanges.append((code, code_verifier))
        claims = {
            "sub": "alice-sub",
            "name": "Alice",
            "email": "alice@example.io",
            "nonce": self.nonce,
        }
        return LoginResult(subject="alice-sub", claims=claims, id_token="id", access_token="a")

    async def refresh(self, refresh_token: str) -> RefreshedTokens:
        return RefreshedTokens(
            access_token="refreshed",
            refresh_token="rotated",
            expires_in=300,
            claims={"sub": "alice-sub"},
            subject="alice-sub",
        )

    async def aclose(self) -> None:
        self.closed = True

    async def end_session_url(self) -> str:
        return "https://auth.example/logout"


def test_user_db_env_block_builds_a_postgres_config(monkeypatch) -> None:
    monkeypatch.delenv("USER_CONNECTION", raising=False)
    monkeypatch.setenv("USER_DB_HOST", "db")
    monkeypatch.setenv("USER_DB_PORT", "5433")
    monkeypatch.setenv("USER_DB_NAME", "user")
    monkeypatch.setenv("USER_DB_USER", "user_app")
    monkeypatch.setenv("USER_DB_PASSWORD", "secret")
    monkeypatch.setenv("USER_DB_SSLMODE", "disable")

    config = _connection_from_env()

    assert config.host == "db"
    assert config.port == 5433
    assert config.database == "user"
    assert config.username == "user_app"
    assert config.sslmode == "disable"


class TestSessionCookie:
    def test_round_trip(self) -> None:
        token = encode_session(subject="alice", secret=SECRET, ttl_seconds=60)
        payload = decode_session(token, SECRET)
        assert payload is not None and payload["sub"] == "alice"
        assert payload["csrf"]

    def test_each_login_gets_its_own_csrf_token(self) -> None:
        first = decode_session(
            encode_session(subject="alice", secret=SECRET, ttl_seconds=60), SECRET
        )
        second = decode_session(
            encode_session(subject="alice", secret=SECRET, ttl_seconds=60), SECRET
        )
        assert first is not None and second is not None
        assert first["csrf"] != second["csrf"]

    def test_wrong_secret_or_tampering_is_no_session(self) -> None:
        token = encode_session(subject="alice", secret=SECRET, ttl_seconds=60)
        assert decode_session(token, "other") is None
        body, signature = token.rsplit(".", 1)
        assert decode_session(f"{body}x.{signature}", SECRET) is None

    def test_expired_session_is_no_session(self) -> None:
        token = encode_session(subject="alice", secret=SECRET, ttl_seconds=60, now=1000)
        assert decode_session(token, SECRET, now=1061) is None

    def test_flow_cookie_round_trip_and_expiry(self) -> None:
        token = encode_flow(
            state="st", nonce="no", code_verifier="verifier", secret=SECRET, now=1000
        )
        flow = decode_flow(token, SECRET, now=1001)
        assert flow is not None and flow["state"] == "st" and flow["verifier"] == "verifier"
        assert decode_flow(token, SECRET, now=2000) is None


class TestWebRoutes:
    def _client(self, oidc: _FakeOidc, user_sync=None):
        app = create_web_app(
            _settings(),
            oidc_client=oidc,
            configure_models=False,
            user_sync=user_sync,
        )
        return TestClient(app)

    def test_anonymous_visitor_is_sent_to_login(self) -> None:
        with self._client(_FakeOidc()) as client:
            response = client.get("/", follow_redirects=False)
            assert response.status_code == 303
            assert response.headers["location"] == "/auth/login"
            assert client.get("/me").status_code == 401

    def test_login_sets_a_flow_cookie_and_redirects_to_the_provider(self) -> None:
        with self._client(_FakeOidc()) as client:
            response = client.get("/auth/login", follow_redirects=False)
            assert response.status_code == 303
            location = response.headers["location"]
            assert location.startswith("https://auth.example/login")
            assert client.cookies.get(COOKIE + "_flow")
            query = parse_qs(urlsplit(location).query)
            assert query["state"][0]
            assert query["nonce"][0]

    def test_callback_rejects_a_mismatched_state(self) -> None:
        with self._client(_FakeOidc()) as client:
            client.get("/auth/login", follow_redirects=False)
            response = client.get(
                "/auth/callback?code=abc&state=forged", follow_redirects=False
            )
            assert response.status_code == 400

    def test_callback_creates_a_session_and_syncs_the_user(self, monkeypatch) -> None:
        _stub_local_user(monkeypatch)
        seen: list[dict] = []

        async def user_sync(claims):
            seen.append(dict(claims))
            return SimpleNamespace(id=1)

        oidc = _FakeOidc()
        with self._client(oidc, user_sync=user_sync) as client:
            login = client.get("/auth/login", follow_redirects=False)
            state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
            response = client.get(
                f"/auth/callback?code=abc&state={state}", follow_redirects=False
            )
            assert response.status_code == 303
            assert response.headers["location"] == "/"
            assert client.cookies.get(COOKIE)
            assert client.cookies.get("RHOSOCIAL_ACCESS") == "a"

            me = client.get("/me")
            assert me.status_code == 200
            assert me.json()["subject"] == "alice-sub"

        assert seen and seen[0]["sub"] == "alice-sub"
        assert oidc.exchanges and oidc.exchanges[0][0] == "abc"
        assert oidc.exchanges[0][1]

    def test_login_next_is_kept_and_callback_returns_there(self) -> None:
        async def user_sync(claims):
            return SimpleNamespace(id=1)

        with self._client(_FakeOidc(), user_sync=user_sync) as client:
            login = client.get("/auth/login?next=/admin/users", follow_redirects=False)
            state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
            response = client.get(
                f"/auth/callback?code=abc&state={state}", follow_redirects=False
            )
            assert response.status_code == 303
            assert response.headers["location"] == "/admin/users"

    def test_login_next_cannot_redirect_to_another_host(self) -> None:
        with self._client(_FakeOidc()) as client:
            client.get(
                "/auth/login?next=https://evil.example/steal", follow_redirects=False
            )
            flow = decode_flow(client.cookies.get(COOKIE + "_flow"), SECRET)
            assert flow is not None and flow["next"] == "/"

    def test_continue_refreshes_an_expired_access_token(self, monkeypatch) -> None:
        _stub_local_user(monkeypatch)
        client = self._client(_FakeOidc())
        with client:
            session = encode_session(
                subject="alice-sub",
                secret=SECRET,
                ttl_seconds=300,
                refresh_token="refresh-1",
                access_exp=1,
            )
            client.cookies.set(COOKIE, session)
            response = client.get("/auth/continue?next=/admin", follow_redirects=False)
            assert response.status_code == 303
            assert response.headers["location"] == "/admin"
            assert client.cookies.get("RHOSOCIAL_ACCESS") == "refreshed"
            values = [c.value for c in client.cookies.jar if c.name == COOKIE]
            updated = decode_session(values[-1], SECRET)
            assert updated is not None and updated["refresh_token"] == "rotated"

    def test_logout_requires_post_and_csrf(self) -> None:
        with self._client(_FakeOidc()) as client:
            client.cookies.set(COOKIE, "junk")
            assert client.get("/auth/logout").status_code == 405
            assert client.post("/auth/logout").status_code == 403

            csrf = CsrfConfig(secure=False)
            token = csrf.issue()
            client.cookies.set(csrf.cookie_name, token)
            response = client.post(
                "/auth/logout",
                data={csrf.form_field: token},
                follow_redirects=False,
            )
            assert response.status_code == 303
            location = response.headers["location"]
            assert location.startswith("https://auth.example/logout")
            assert "post_logout_redirect_uri=" in location
            assert "client_id=user_app" in location
            cleared = response.headers.get("set-cookie", "").lower()
            assert COOKIE in cleared
            assert "max-age=0" in cleared


class TestCsrfCookie:
    """The double-submit token: configured name, same scope as the session.

    The stack runs every surface on its own host of one parent domain, so a
    host-only CSRF cookie would never reach the sibling surfaces that validate
    the echoed token.
    """

    def _page_cookie(self, monkeypatch, **overrides) -> str:
        _stub_local_user(monkeypatch)
        _stub_dashboard(monkeypatch)
        settings = replace(_settings(), **overrides)
        app = create_web_app(settings, oidc_client=_FakeOidc(), configure_models=False)
        with TestClient(app) as client:
            client.cookies.set(
                COOKIE,
                encode_session(subject="alice-sub", secret=SECRET, ttl_seconds=300),
            )
            page = client.get("/")
            assert page.status_code == 200
            assert page.headers.get("set-cookie")
            return page.headers["set-cookie"].lower()

    def test_the_default_name_is_still_csrf_token(self, monkeypatch) -> None:
        cookie = self._page_cookie(monkeypatch)

        assert cookie.startswith("csrf_token=")
        # No configured domain keeps the cookie host-only, as before.
        assert "domain=" not in cookie

    def test_the_configured_name_and_domain_are_used(self, monkeypatch) -> None:
        cookie = self._page_cookie(
            monkeypatch, csrf_cookie="rho_csrf", cookie_domain=".rho.im"
        )

        assert cookie.startswith("rho_csrf=")
        assert "domain=.rho.im" in cookie
        assert "path=/" in cookie
        assert "samesite=lax" in cookie
