# tests/user_app/test_i18n.py
"""Locale resolution, the preference cookie and Chinese rendering."""

from __future__ import annotations

from fastapi.testclient import TestClient
from rhosocial.user.identity import federation
from rhosocial.user_app.profile import create_user_async
from rhosocial.user.rbac.models import (
    AsyncPermission,
    AsyncRole,
    AsyncRolePermission,
    AsyncUserRole,
)
from rhosocial.user_app.i18n import normalize_locale, preferred_locale, resolve_locale
from rhosocial.user_app.session import encode_session
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app

SECRET = "i18n-session-secret"
COOKIE = "ut_session"
ADMIN_SUB = "i18n-admin"


def _settings() -> Settings:
    return Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        session_secret=SECRET,
        session_cookie=COOKIE,
        session_secure=False,
    )


def test_locale_tags_normalize_to_the_shipped_catalogue() -> None:
    assert normalize_locale("zh") == "zh_CN"
    assert normalize_locale("zh-CN") == "zh_CN"
    assert normalize_locale("zh-Hans-CN") == "zh_CN"
    assert normalize_locale("en-US") == "en"
    assert normalize_locale("fr") is None
    assert normalize_locale("") is None


def test_accept_language_quality_and_order_decide() -> None:
    assert preferred_locale("fr-FR, zh-CN;q=0.8, en;q=0.5") == "zh_CN"
    assert preferred_locale("en;q=0.4, zh;q=0.9") == "zh_CN"
    assert preferred_locale("fr-FR") is None
    assert preferred_locale("") is None


def test_cookie_wins_over_the_browser_list() -> None:
    assert resolve_locale("zh_CN", "en-US,en;q=0.9") == "zh_CN"
    assert resolve_locale("en", "zh-CN") == "en"
    assert resolve_locale(None, "zh-CN") == "zh_CN"
    assert resolve_locale(None, None) == "en"


async def _admin_client() -> TestClient:
    admin = await create_user_async("i18n-admin", "i18n-admin@example.io")
    role = AsyncRole(name="i18n-admin", description="test administrator")
    await role.save()
    permission = AsyncPermission(name="user.users:read", resource="user.users", action="read")
    await permission.save()
    await AsyncRolePermission(role_id=role.id, permission_id=permission.id).save()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)
    app = create_web_app(_settings(), configure_models=False)
    client = TestClient(app, base_url="https://testserver")
    client.cookies.set(
        COOKIE,
        encode_session(subject=ADMIN_SUB, secret=SECRET, ttl_seconds=300, name="Admin"),
    )
    return client


async def test_chinese_cookie_renders_chinese_shell(db):
    client = await _admin_client()
    with client:
        client.cookies.set("RHOSOCIAL_LOCALE", "zh_CN")
        page = client.get("/admin/users")

    assert page.status_code == 200
    assert "用户" in page.text
    assert "搜索" in page.text
    assert 'lang="zh-CN"' in page.text


async def test_accept_language_chooses_chinese_without_a_cookie(db):
    client = await _admin_client()
    with client:
        page = client.get("/admin/users", headers={"Accept-Language": "zh-CN,zh;q=0.9"})

    assert page.status_code == 200
    assert "用户" in page.text


def test_switching_language_sets_the_cookie_and_keeps_relative_redirects() -> None:
    app = create_web_app(_settings(), configure_models=False)
    with TestClient(app, base_url="https://testserver") as client:
        switched = client.get("/locale/zh_CN?next=/admin/users", follow_redirects=False)
        unsafe = client.get("/locale/en?next=//evil.example", follow_redirects=False)
        unknown = client.get("/locale/fr")
        final_cookie = client.cookies.get("RHOSOCIAL_LOCALE")

    assert switched.status_code == 303
    assert switched.headers["location"] == "/admin/users"
    assert final_cookie == "en"  # the later switch wins
    assert unsafe.headers["location"] == "/"
    assert unknown.status_code == 400


def test_an_expired_login_asks_the_person_to_sign_in_again() -> None:
    app = create_web_app(_settings(), configure_models=False)
    with TestClient(app, base_url="https://testserver") as client:
        english = client.get("/auth/callback?code=code&state=stale")
        client.cookies.set("RHOSOCIAL_LOCALE", "zh_CN")
        chinese = client.get("/auth/callback?code=code&state=stale")

    assert "auth.state_invalid" in english.text
    assert "Your sign-in has expired; please sign in again." in english.text
    assert "登录已过期，请重新登录。" in chinese.text


async def test_not_found_is_localized_and_carries_a_code(db):
    client = await _admin_client()
    with client:
        client.cookies.set("RHOSOCIAL_LOCALE", "zh_CN")
        page = client.get("/admin/users/999")

    assert page.status_code == 404
    assert "未找到用户 999。" in page.text
    assert "user.not_found" in page.text
