# tests/identity/test_local_login_surface.py
"""The login surface mounted into a *foreign* FastAPI application.

Nothing here is the shipped application: the app is a bare ``FastAPI()`` with a
base shell of its own, a fake username lookup, a fake password check and a fake
account-state source.  What the tests prove is what another service relies on:
the router mounts anywhere, the page extends *that* application's shell, the
six languages come with the library, the cookie stays host-only, and every
refusal is a stable code.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient

from rhosocial.user.identity.session import AccountState, LocalSessionCodec
from rhosocial.user.identity.web import (
    LocalLoginCookie,
    LocalLoginCsrf,
    LocalLoginLocale,
    LocalLoginSurface,
)

SECRET = "foreign-surface-secret"
COOKIE = "SERVICE_SESSION"
CSRF = "csrf_token"
USER_ID = 7
EPOCH = 4

#: The six shipped languages, one field label each.
USERNAME_LABELS = {
    "en": "Username",
    "zh_CN": "用户名",
    "ar": "اسم المستخدم",
    "fr": "Nom d’utilisateur",
    "ru": "Имя пользователя",
    "es": "Nombre de usuario",
}

SHELL = """<!doctype html>
<html lang="{{ locale|replace('_', '-') }}" dir="{{ direction }}">
<head><title>{{ title }}</title></head>
<body>
<header data-shell="foreign"><span>service shell</span></header>
<main>{% block content %}{% endblock %}</main>
</body>
</html>
"""


class Users:
    """A foreign application's username directory."""

    def __init__(self, names=("alice",)):
        self.names = set(names)

    async def find_user(self, username: str):
        if username not in self.names:
            return None
        return SimpleNamespace(id=USER_ID, session_epoch=EPOCH)


class Passwords:
    """A foreign application's credential check."""

    def __init__(self, password: str = "secret"):
        self.password = password
        self.refused: list[str] = []

    async def check(self, user, password: str) -> bool:
        return password == self.password

    async def refuse(self, password: str) -> None:
        self.refused.append(password)


class Accounts:
    """The account row, movable like a deactivation would move it."""

    def __init__(self, status: str = "active", epoch: int = EPOCH):
        self.status = status
        self.epoch = epoch

    async def load(self, subject: str):
        if not subject.isdigit() or int(subject) != USER_ID:
            return None
        return AccountState(user_id=USER_ID, status=self.status, session_epoch=self.epoch)


class ShellFactory:
    """The per-locale environment factory the shipped application uses."""

    def __init__(self, directory):
        self.directory = directory
        self.asked: list[str] = []

    def __call__(self, locale: str) -> Jinja2Templates:
        self.asked.append(locale)
        return Jinja2Templates(directory=str(self.directory))


@pytest.fixture
def shell(tmp_path):
    (tmp_path / "shell.html").write_text(SHELL, encoding="utf-8")
    return tmp_path


def _surface(shell, *, users=None, passwords=None, accounts=None, templates=None,
             login_path="/auth/login", logout_path="/auth/logout",
             logout_redirect="/", cookie_domain="", secure=False) -> LocalLoginSurface:
    return LocalLoginSurface(
        usernames=users or Users(),
        passwords=passwords or Passwords(),
        accounts=accounts or Accounts(),
        secret=SECRET,
        cookie=LocalLoginCookie(
            name=COOKIE,
            secure=secure,
            samesite="lax",
            path="/",
            max_age=3600,
            domain=cookie_domain,
        ),
        csrf=LocalLoginCsrf(
            cookie_name=CSRF,
            form_field=CSRF,
            same_site="lax",
            secure=secure,
            domain=cookie_domain,
        ),
        templates=templates if templates is not None else shell,
        base_template="shell.html",
        locale=LocalLoginLocale(cookie_name="RHOSOCIAL_LOCALE"),
        login_path=login_path,
        logout_path=logout_path,
        logout_redirect=logout_redirect,
    )


def _client(surface: LocalLoginSurface, *, base_url: str = "http://service") -> TestClient:
    app = FastAPI()
    surface.mount_assets(app)
    app.include_router(surface.router)
    return TestClient(app, base_url=base_url)


def _sign_in(client: TestClient, *, username: str = "alice", password: str = "secret",
             next_path: str | None = None):
    page = client.get("/auth/login")
    assert page.status_code == 200
    token = client.cookies.get(CSRF)
    data = {"username": username, "password": password, CSRF: token}
    if next_path is not None:
        data["next"] = next_path
    return client.post("/auth/login", data=data, follow_redirects=False)


class TestMounting:
    def test_the_form_renders_inside_the_hosts_shell(self, shell) -> None:
        with _client(_surface(shell)) as client:
            page = client.get("/auth/login")

        assert page.status_code == 200
        # The host's shell is the frame, not a second page of the library's.
        assert 'data-shell="foreign"' in page.text
        assert "service shell" in page.text
        assert 'action="/auth/login"' in page.text
        assert 'name="username"' in page.text
        assert 'name="password"' in page.text
        assert f'name="{CSRF}"' in page.text

    def test_the_shared_stylesheets_are_served_by_this_process(self, shell) -> None:
        with _client(_surface(shell)) as client:
            assert client.get("/static/webui/tokens.css").status_code == 200
            assert client.get("/static/webui/base.css").status_code == 200

    def test_a_custom_path_moves_the_form_and_its_action(self, shell) -> None:
        surface = _surface(shell, login_path="/signin", logout_path="/signout")
        with _client(surface) as client:
            page = client.get("/signin")

        assert page.status_code == 200
        assert 'action="/signin"' in page.text
        assert "/auth/login" not in page.text

    def test_the_router_makes_a_second_mount_a_second_sign_in(self, shell) -> None:
        """Two different hosts can each mount the same class independently."""
        first = _surface(shell)
        second = _surface(shell, users=Users(names=("bob",)))
        with _client(first) as alpha, _client(second) as beta:
            assert alpha.get("/auth/login").status_code == 200
            assert beta.get("/auth/login").status_code == 200
            assert _sign_in(beta, username="alice").status_code == 401
            assert _sign_in(beta, username="bob").status_code == 303


class TestLanguages:
    @pytest.mark.parametrize("locale", tuple(USERNAME_LABELS))
    def test_every_language_renders_its_own_label(self, shell, locale) -> None:
        with _client(_surface(shell)) as client:
            page = client.get("/auth/login", headers={"Accept-Language": locale})

        assert page.status_code == 200
        assert USERNAME_LABELS[locale] in page.text
        assert f'dir="{"rtl" if locale == "ar" else "ltr"}"' in page.text
        assert f'lang="{locale.replace("_", "-")}"' in page.text

    @pytest.mark.parametrize(
        ("tag", "expected"),
        [("zh-TW", "用户名"), ("zh-Hant", "用户名"), ("pt-BR", "Nombre de usuario"),
         ("uk-UA", "Имя пользователя"), ("fa", "اسم المستخدم"), ("de-DE", "Username")],
    )
    def test_tags_are_mapped_onto_the_shipped_catalogues(self, shell, tag, expected) -> None:
        with _client(_surface(shell)) as client:
            page = client.get("/auth/login", headers={"Accept-Language": tag})
        assert expected in page.text

    def test_the_remembered_choice_beats_the_browser_list(self, shell) -> None:
        with _client(_surface(shell)) as client:
            client.cookies.set("RHOSOCIAL_LOCALE", "fr")
            page = client.get("/auth/login", headers={"Accept-Language": "ru"})
        assert USERNAME_LABELS["fr"] in page.text

    def test_a_host_declared_locale_is_honoured(self, shell) -> None:
        """A host that already negotiated leaves its answer in request.state."""
        surface = _surface(shell)
        app = FastAPI()
        surface.mount_assets(app)
        app.include_router(surface.router)

        @app.middleware("http")
        async def decide(request, call_next):
            request.state.locale = "es"
            return await call_next(request)

        with TestClient(app, base_url="http://service") as client:
            page = client.get("/auth/login", headers={"Accept-Language": "en"})
        assert USERNAME_LABELS["es"] in page.text

    def test_a_factory_is_asked_for_the_decided_locale(self, shell) -> None:
        factory = ShellFactory(shell)
        with _client(_surface(shell, templates=factory)) as client:
            client.get("/auth/login", headers={"Accept-Language": "ar"})
        assert factory.asked == ["ar"]


class TestSignIn:
    def test_a_valid_sign_in_sets_a_host_only_cookie(self, shell) -> None:
        with _client(_surface(shell)) as client:
            response = _sign_in(client)
            token = client.cookies.get(COOKIE)

        assert response.status_code == 303
        assert response.headers["location"] == "/"
        session = LocalSessionCodec.decode(token, SECRET)
        assert session is not None
        assert session.subject == str(USER_ID)
        assert session.session_epoch == EPOCH
        header = response.headers["set-cookie"].lower()
        assert header.startswith(COOKIE.lower() + "=")
        assert "httponly" in header and "samesite=lax" in header
        assert "domain=" not in header

    def test_a_configured_domain_is_emitted_when_asked_for(self, shell) -> None:
        with _client(_surface(shell, cookie_domain=".example.test")) as client:
            response = _sign_in(client)
        assert "domain=.example.test" in response.headers["set-cookie"].lower()

    @pytest.mark.parametrize(
        ("requested", "expected"),
        [("/reports", "/reports"), ("https://evil.example/steal", "/"),
         ("//evil.example/steal", "/"), ("", "/")],
    )
    def test_only_a_local_return_path_is_honoured(self, shell, requested, expected) -> None:
        with _client(_surface(shell)) as client:
            response = _sign_in(client, next_path=requested)
        assert response.headers["location"] == expected

    def test_a_valid_cookie_skips_the_form(self, shell) -> None:
        with _client(_surface(shell)) as client:
            _sign_in(client)
            response = client.get("/auth/login?next=/reports", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/reports"

    def test_the_csrf_token_is_rotated_after_a_sign_in(self, shell) -> None:
        with _client(_surface(shell)) as client:
            page = client.get("/auth/login")
            assert page.status_code == 200
            before = client.cookies.get(CSRF)
            client.post(
                "/auth/login",
                data={"username": "alice", "password": "secret", CSRF: before},
                follow_redirects=False,
            )
            after = client.cookies.get(CSRF)
        assert before and after and before != after


class TestRefusals:
    def test_an_unknown_username_costs_the_same_and_is_refused(self, shell) -> None:
        passwords = Passwords()
        with _client(_surface(shell, passwords=passwords)) as client:
            response = _sign_in(client, username="ghost", password="x")

        assert response.status_code == 401
        assert "auth.invalid_credentials" in response.text
        assert passwords.refused == ["x"]
        assert COOKIE not in response.headers.get("set-cookie", "")

    def test_a_wrong_password_is_refused(self, shell) -> None:
        with _client(_surface(shell)) as client:
            response = _sign_in(client, password="wrong")
        assert response.status_code == 401
        assert "auth.invalid_credentials" in response.text

    def test_a_disabled_account_is_refused(self, shell) -> None:
        with _client(_surface(shell, accounts=Accounts(status="disabled"))) as client:
            response = _sign_in(client)
        assert response.status_code == 403
        assert "auth.user_disabled" in response.text
        assert COOKIE not in response.headers.get("set-cookie", "")

    def test_a_missing_csrf_token_is_refused(self, shell) -> None:
        with _client(_surface(shell)) as client:
            response = client.post(
                "/auth/login", data={"username": "alice", "password": "secret"},
                follow_redirects=False,
            )
        assert response.status_code == 403
        assert "auth.csrf_invalid" in response.text

    def test_a_cookie_without_the_field_is_refused(self, shell) -> None:
        with _client(_surface(shell)) as client:
            client.get("/auth/login")
            response = client.post(
                "/auth/login", data={"username": "alice", "password": "secret"},
                follow_redirects=False,
            )
        assert response.status_code == 403
        assert "auth.csrf_invalid" in response.text

    def test_a_mismatched_token_is_refused(self, shell) -> None:
        with _client(_surface(shell)) as client:
            client.get("/auth/login")
            response = client.post(
                "/auth/login",
                data={"username": "alice", "password": "secret", CSRF: "forged"},
                follow_redirects=False,
            )
        assert response.status_code == 403
        assert "auth.csrf_invalid" in response.text


class TestSignOut:
    def test_logout_requires_the_post_and_the_token(self, shell) -> None:
        with _client(_surface(shell)) as client:
            _sign_in(client)
            assert client.get("/auth/logout").status_code == 405
            assert client.post("/auth/logout").status_code == 403

    def test_logout_clears_the_cookie(self, shell) -> None:
        with _client(_surface(shell), ) as client:
            _sign_in(client)
            token = client.cookies.get(CSRF)
            response = client.post(
                "/auth/logout", data={CSRF: token}, follow_redirects=False
            )

        assert response.status_code == 303
        assert response.headers["location"] == "/"
        cleared = response.headers.get("set-cookie", "").lower()
        assert COOKIE.lower() in cleared and "max-age=0" in cleared

    def test_logout_clears_the_extra_cookie_a_host_names(self, shell) -> None:
        surface = LocalLoginSurface(
            usernames=Users(),
            passwords=Passwords(),
            accounts=Accounts(),
            secret=SECRET,
            cookie=LocalLoginCookie(
                name=COOKIE, secure=False, samesite="lax", path="/", max_age=3600
            ),
            csrf=LocalLoginCsrf(
                cookie_name=CSRF, form_field=CSRF, same_site="lax", secure=False
            ),
            templates=shell,
            base_template="shell.html",
            locale=LocalLoginLocale(cookie_name="RHOSOCIAL_LOCALE"),
            extra_to_clear=("SECOND_SESSION",),
        )
        with _client(surface) as client:
            _sign_in(client)
            token = client.cookies.get(CSRF)
            response = client.post(
                "/auth/logout", data={CSRF: token}, follow_redirects=False
            )
        cleared = response.headers.get_list("set-cookie")
        assert any(line.lower().startswith("second_session=") for line in cleared)
