# tests/user_app/test_i18n.py
"""Locale resolution, the preference cookie and localized rendering."""

from __future__ import annotations

import re

import pytest
from babel.messages.pofile import read_po
from fastapi.testclient import TestClient
from rhosocial.user.models.identity import federation
from rhosocial.user_app.profile import create_user_async
from rhosocial.user.models.rbac.models import (
    AsyncPermission,
    AsyncRole,
    AsyncRolePermission,
    AsyncUserRole,
)
from rhosocial.user_app.i18n import (
    DEFAULT_LOCALE,
    LOCALES_DIR,
    SUPPORTED_LOCALES,
    normalize_locale,
    preferred_locale,
    resolve_locale,
    text_direction,
    translations,
)
from rhosocial.user_app.session import encode_session
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app

SECRET = "i18n-session-secret"
COOKIE = "ut_session"
ADMIN_SUB = "i18n-admin"

#: One label per catalogue, so a load failure or an empty file cannot pass.
SIGN_OUT = {
    "en": "Sign out",
    "zh_CN": "退出登录",
    "ar": "تسجيل الخروج",
    "fr": "Se déconnecter",
    "ru": "Выйти",
    "es": "Cerrar sesión",
}

#: The switcher shows each language in its own name.
NATIVE_NAMES = ("English", "简体中文", "العربية", "Français", "Русский", "Español")


def _settings() -> Settings:
    return Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        session_secret=SECRET,
        session_cookie=COOKIE,
        session_secure=False,
    )


def test_the_six_united_nations_working_languages_are_shipped() -> None:
    assert SUPPORTED_LOCALES == ("en", "zh_CN", "ar", "fr", "ru", "es")
    assert DEFAULT_LOCALE == "en"


def test_locale_tags_normalize_to_the_shipped_catalogue() -> None:
    assert normalize_locale("en") == "en"
    assert normalize_locale("en-US") == "en"
    assert normalize_locale("zh") == "zh_CN"
    assert normalize_locale("zh-CN") == "zh_CN"
    assert normalize_locale("zh-Hans-CN") == "zh_CN"
    assert normalize_locale("zh-TW") == "zh_CN"
    assert normalize_locale("zh-HK") == "zh_CN"
    assert normalize_locale("zh-Hant") == "zh_CN"
    assert normalize_locale("ar") == "ar"
    assert normalize_locale("ar-EG") == "ar"
    assert normalize_locale("fr") == "fr"
    assert normalize_locale("fr-CA") == "fr"
    assert normalize_locale("ru") == "ru"
    assert normalize_locale("ru-RU") == "ru"
    assert normalize_locale("es") == "es"
    assert normalize_locale("es-419") == "es"
    assert normalize_locale("es-AR") == "es"
    assert normalize_locale("") is None
    assert normalize_locale(None) is None


def test_close_languages_use_the_nearest_catalogue_not_english() -> None:
    assert normalize_locale("pt") == "es"
    assert normalize_locale("pt-BR") == "es"
    assert normalize_locale("gl-ES") == "es"
    assert normalize_locale("ca") == "es"
    assert normalize_locale("uk") == "ru"
    assert normalize_locale("uk-UA") == "ru"
    assert normalize_locale("be-BY") == "ru"
    assert normalize_locale("fa-IR") == "ar"
    assert normalize_locale("ur-PK") == "ar"


def test_unrelated_languages_fall_back_to_english() -> None:
    assert normalize_locale("de") is None
    assert normalize_locale("de-DE") is None
    assert normalize_locale("ja-JP") is None
    assert resolve_locale(None, "de-DE") == "en"


def test_accept_language_quality_and_order_decide() -> None:
    assert preferred_locale("de-DE, zh-CN;q=0.8, en;q=0.5") == "zh_CN"
    assert preferred_locale("en;q=0.4, zh;q=0.9") == "zh_CN"
    assert preferred_locale("zh-TW") == "zh_CN"
    assert preferred_locale("fr-FR, en;q=0.6") == "fr"
    assert preferred_locale("es-419, en;q=0.6") == "es"
    assert preferred_locale("pt-BR") == "es"
    assert preferred_locale("uk-UA") == "ru"
    assert preferred_locale("de-DE") is None
    assert preferred_locale("") is None


def test_cookie_wins_over_the_browser_list() -> None:
    assert resolve_locale("zh_CN", "en-US,en;q=0.9") == "zh_CN"
    assert resolve_locale("en", "zh-CN") == "en"
    assert resolve_locale("ar", "en-US,en;q=0.9") == "ar"
    assert resolve_locale(None, "zh-CN") == "zh_CN"
    assert resolve_locale(None, "uk-UA") == "ru"
    assert resolve_locale(None, None) == "en"


def test_only_arabic_is_right_to_left() -> None:
    assert text_direction("ar") == "rtl"
    for locale in ("en", "zh_CN", "fr", "ru", "es"):
        assert text_direction(locale) == "ltr"


def test_the_stylesheet_mirrors_the_layout_for_right_to_left() -> None:
    sheet = (LOCALES_DIR.parent / "static" / "app.css").read_text(encoding="utf-8")
    for selector in (
        '[dir="rtl"] .skip-link',
        '[dir="rtl"] .account',
        '[dir="rtl"] .menu__panel',
        '[dir="rtl"] .table th',
    ):
        assert selector in sheet


@pytest.mark.parametrize("locale", SUPPORTED_LOCALES)
def test_each_catalogue_translates_the_sign_out_label(locale: str) -> None:
    assert translations(locale).gettext("Sign out") == SIGN_OUT[locale]


def test_every_catalogue_covers_the_extracted_template() -> None:
    with (LOCALES_DIR / "messages.pot").open("rb") as stream:
        template = read_po(stream)
    msgids = [message.id for message in template if message.id]
    assert msgids

    for locale in SUPPORTED_LOCALES:
        if locale == DEFAULT_LOCALE:
            continue
        path = LOCALES_DIR / locale / "LC_MESSAGES" / "messages.po"
        assert path.is_file(), path
        with path.open("rb") as stream:
            catalog = read_po(stream)
        assert not catalog.fuzzy, locale
        missing = []
        for msgid in msgids:
            message = catalog.get(msgid)
            if message is None or not message.string:
                missing.append(msgid)
        assert not missing, f"{locale} misses {missing}"


async def _admin_client() -> TestClient:
    admin = await create_user_async("i18n-admin", "i18n-admin@example.io")
    role = AsyncRole(name="i18n-admin", description="test administrator")
    await role.save()
    permission = AsyncPermission(
        name="user.users:read", resource="user.users", action="read"
    )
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
    assert 'dir="ltr"' in page.text


async def test_the_switcher_lists_six_languages_with_native_names(db):
    client = await _admin_client()
    with client:
        page = client.get("/admin/users")

    assert page.status_code == 200
    assert 'class="locale-switch__select"' in page.text
    for name in NATIVE_NAMES:
        assert name in page.text
    for code in ("en", "zh-CN", "ar", "fr", "ru", "es"):
        assert f'value="/locale/{code}?next=/admin/users"' in page.text


async def test_the_switcher_marks_the_current_language_as_selected(db):
    client = await _admin_client()
    with client:
        client.cookies.set("RHOSOCIAL_LOCALE", "ru")
        page = client.get("/admin/users")

    assert page.status_code == 200
    options = re.findall(r"<option\b[^>]*>.*?</option>", page.text, re.S)
    selected = [option for option in options if " selected" in option]
    assert len(selected) == 1
    assert "Русский" in selected[0]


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
        unknown = client.get("/locale/de")
        arabic = client.get("/locale/ar?next=/admin/users", follow_redirects=False)
        final_cookie = client.cookies.get("RHOSOCIAL_LOCALE")

    assert switched.status_code == 303
    assert switched.headers["location"] == "/admin/users"
    assert arabic.status_code == 303
    assert arabic.headers["location"] == "/admin/users"
    assert final_cookie == "ar"  # the later switch wins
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


def test_an_arabic_page_is_right_to_left() -> None:
    app = create_web_app(_settings(), configure_models=False)
    with TestClient(app, base_url="https://testserver") as client:
        client.cookies.set("RHOSOCIAL_LOCALE", "ar")
        page = client.get("/auth/callback?code=code&state=stale")

    assert page.status_code == 400
    assert '<html lang="ar" dir="rtl">' in page.text
    assert "انتهت صلاحية تسجيل دخولك؛ يرجى تسجيل الدخول مرة أخرى." in page.text


async def test_not_found_is_localized_and_carries_a_code(db):
    client = await _admin_client()
    with client:
        client.cookies.set("RHOSOCIAL_LOCALE", "zh_CN")
        page = client.get("/admin/users/999")

    assert page.status_code == 404
    assert "未找到用户 999。" in page.text
    assert "user.not_found" in page.text
