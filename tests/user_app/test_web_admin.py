# tests/user_app/test_web_admin.py
"""Management pages: RBAC guard, SSR tables and the one CSRF-protected write."""

from __future__ import annotations

from fastapi.testclient import TestClient
from rhosocial.user.models.identity import federation
from rhosocial.user_app.profile import create_user_async
from rhosocial.user_app.management import update_user_profile_async
from rhosocial.user.models.rbac.models import (
    AsyncPermission,
    AsyncRole,
    AsyncRolePermission,
    AsyncUserRole,
)
from rhosocial.user_app.session import decode_session, encode_session
from rhosocial.user_app.settings import Settings
from rhosocial.user_app.web import create_web_app

SECRET = "admin-session-secret"
COOKIE = "ut_session"
ADMIN_SUB = "admin-sub"
PLAIN_SUB = "plain-sub"


def _settings() -> Settings:
    return Settings(
        connection=None,
        bearer_token="operator-key",
        trusted_domains=("testserver",),
        session_secret=SECRET,
        session_cookie=COOKIE,
        session_secure=False,
    )


async def _grant(role, resource: str, action: str) -> None:
    permission = AsyncPermission(name=f"{resource}:{action}", resource=resource, action=action)
    await permission.save()
    await AsyncRolePermission(role_id=role.id, permission_id=permission.id).save()


async def _admin_role() -> AsyncRole:
    role = AsyncRole(name="admin", description="test administrator")
    await role.save()
    await _grant(role, "user.users", "read")
    await _grant(role, "user.users", "write")
    await _grant(role, "user.roles", "read")
    await _grant(role, "user.roles", "write")
    await _grant(role, "user.groups", "read")
    await _grant(role, "user.groups", "write")
    await _grant(role, "user.audits", "read")
    return role


def _client(app) -> TestClient:
    return TestClient(app, base_url="https://testserver")


def _login(client: TestClient, subject: str, name: str = "Admin") -> None:
    client.cookies.set(
        COOKIE, encode_session(subject=subject, secret=SECRET, ttl_seconds=300, name=name)
    )


async def test_an_admin_can_read_the_user_and_group_pages(db):
    admin = await create_user_async("admin", "admin@example.io")
    role = await _admin_role()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, ADMIN_SUB)
        assert client.get("/admin/users").status_code == 200
        detail = client.get(f"/admin/users/{admin.id}")
        assert detail.status_code == 200
        assert "admin@example.io" in detail.text
        assert client.get("/admin/groups").status_code == 200
        assert client.get("/admin/roles").status_code == 200
        assert client.get("/admin/audits").status_code == 200


async def test_a_user_without_the_permission_is_refused(db):
    plain = await create_user_async("plain", "plain@example.io")
    await federation.link_external_identity_async(plain, "keycloak", PLAIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, PLAIN_SUB, "Plain")
        response = client.get("/admin/users")
        assert response.status_code == 403
        assert "user.users:read" in response.text


async def test_assigning_a_role_checks_csrf_and_writes_the_link(db):
    admin = await create_user_async("admin", "admin@example.io")
    target = await create_user_async("target", "target@example.io")
    role = await _admin_role()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, ADMIN_SUB)
        detail = client.get(f"/admin/users/{target.id}")
        assert detail.status_code == 200
        token = client.cookies.get("csrf_token")
        assert token

        refused = client.post(
            f"/admin/users/{target.id}/roles",
            data={"role_id": str(role.id), "csrf_token": "forged"},
        )
        assert refused.status_code == 403

        accepted = client.post(
            f"/admin/users/{target.id}/roles",
            data={"role_id": str(role.id), "csrf_token": token},
            follow_redirects=False,
        )
        assert accepted.status_code == 303

    links = await AsyncUserRole.query().where(AsyncUserRole.c.user_id == target.id).all()
    assert [link.role_id for link in links] == [role.id]


async def test_group_create_member_add_remove_and_profile_edit(db):
    admin = await create_user_async("admin", "admin@example.io")
    target = await create_user_async("target", "target@example.io")
    role = await _admin_role()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, ADMIN_SUB)

        groups_page = client.get("/admin/groups")
        token = client.cookies.get("csrf_token")
        created = client.post(
            "/admin/groups",
            data={"name": "platform", "csrf_token": token},
            follow_redirects=False,
        )
        assert created.status_code == 303

        from rhosocial.user.models.rbac.groups import AsyncGroup, AsyncUserGroup

        group = (await AsyncGroup.query().where(AsyncGroup.c.name == "platform").all())[0]
        client.get(f"/admin/groups/{group.id}")
        token = client.cookies.get("csrf_token")
        added = client.post(
            f"/admin/groups/{group.id}/members",
            data={"user_id": str(target.id), "csrf_token": token},
            follow_redirects=False,
        )
        assert added.status_code == 303
        members = await AsyncUserGroup.query().where(
            AsyncUserGroup.c.group_id == group.id
        ).all()
        assert [row.user_id for row in members] == [target.id]

        client.get(f"/admin/groups/{group.id}")
        token = client.cookies.get("csrf_token")
        removed = client.post(
            f"/admin/groups/{group.id}/members/{target.id}/remove",
            data={"csrf_token": token},
            follow_redirects=False,
        )
        assert removed.status_code == 303
        assert await AsyncUserGroup.query().where(
            AsyncUserGroup.c.group_id == group.id
        ).all() == []

        client.get(f"/admin/users/{target.id}")
        token = client.cookies.get("csrf_token")
        edited = client.post(
            f"/admin/users/{target.id}/profile",
            data={
                "username": "target-renamed",
                "email": "target-renamed@example.io",
                "display_name": "Renamed Target",
                "status": "disabled",
                "csrf_token": token,
            },
            follow_redirects=False,
        )
        assert edited.status_code == 303

    from rhosocial.user_app.management import get_user_async

    data = await get_user_async(target.id)
    assert data is not None
    assert data["username"] == "target-renamed"
    assert data["status"] == "disabled"
    assert groups_page.status_code == 200


async def test_pages_ship_one_stylesheet_and_a_vendored_htmx(db):
    admin = await create_user_async("admin", "admin@example.io")
    role = await _admin_role()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, ADMIN_SUB)
        page = client.get("/admin/users")
        assert page.status_code == 200
        assert "/static/app.css" in page.text
        assert "/static/htmx.min.js" in page.text
        assert "/static/app.js" in page.text
        assert 'class="brand__mark"' in page.text
        assert 'class="menu"' in page.text
        assert "Signed in as" in page.text
        assert 'method="post" action="/auth/logout"' in page.text
        assert "<footer" in page.text

        css = client.get("/static/app.css")
        assert css.status_code == 200
        assert "--accent" in css.text

        htmx = client.get("/static/htmx.min.js")
        assert htmx.status_code == 200
        assert "htmx" in htmx.text


async def test_user_search_filters_and_renders_a_partial_for_htmx(db):
    admin = await create_user_async("admin", "admin@example.io")
    await create_user_async("target-user", "target@example.io")
    await create_user_async("nobody-user", "nobody@example.io")
    role = await _admin_role()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, ADMIN_SUB)

        full = client.get("/admin/users", params={"q": "target"})
        assert full.status_code == 200
        assert "target@example.io" in full.text
        assert "nobody@example.io" not in full.text
        assert "<html" in full.text.lower()

        partial = client.get(
            "/admin/users", params={"q": "target"}, headers={"HX-Request": "true"}
        )
        assert partial.status_code == 200
        assert "target@example.io" in partial.text
        assert "nobody@example.io" not in partial.text
        assert "<html" not in partial.text.lower()
        assert "<nav" not in partial.text.lower()


async def test_user_content_is_html_escaped_in_text_and_attributes(db):
    admin = await create_user_async("admin", "admin@example.io")
    target = await create_user_async("target", "target@example.io")
    role = await _admin_role()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)

    hostile = "\"><script>alert('x')</script>"
    await update_user_profile_async(target.id, display_name=hostile)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, ADMIN_SUB)

        detail = client.get(f"/admin/users/{target.id}")
        assert detail.status_code == 200
        assert "&lt;script&gt;" in detail.text
        assert hostile not in detail.text

        search = client.get("/admin/users", params={"q": hostile})
        assert search.status_code == 200
        assert "&lt;script&gt;" in search.text
        assert hostile not in search.text


async def test_every_tab_shares_one_csrf_token(db):
    admin = await create_user_async("admin", "admin@example.io")
    target = await create_user_async("target", "target@example.io")
    role = await _admin_role()
    await AsyncUserRole(user_id=admin.id, role_id=role.id).save()
    await federation.link_external_identity_async(admin, "keycloak", ADMIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, ADMIN_SUB)

        client.get(f"/admin/users/{target.id}")
        first = client.cookies.get("csrf_token")
        assert first

        client.get("/admin/groups")
        second = client.cookies.get("csrf_token")
        assert second == first

        payload = decode_session(client.cookies.get(COOKIE), SECRET)
        assert payload is not None and payload["csrf"] == first

        accepted = client.post(
            f"/admin/users/{target.id}/roles",
            data={"role_id": str(role.id), "csrf_token": first},
            follow_redirects=False,
        )
        assert accepted.status_code == 303


async def test_account_page_shows_preferences_and_the_linked_identity(db):
    from rhosocial.user_app.preferences import update_preferences_async

    user = await create_user_async("account-owner", "owner@example.io")
    await federation.link_external_identity_async(user, "keycloak", PLAIN_SUB)
    await update_preferences_async(
        user, locale="zh_CN", timezone="Asia/Shanghai", currency="CNY"
    )

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, PLAIN_SUB, name="Owner")
        page = client.get("/")

        assert page.status_code == 200
        assert "Asia/Shanghai" in page.text
        assert 'value="CNY"' in page.text
        assert "keycloak" in page.text
        assert PLAIN_SUB in page.text
        assert 'action="/account/preferences"' in page.text


async def test_saving_preferences_updates_the_table_and_the_locale_cookie(db):
    from rhosocial.user_app.preferences import get_preferences_async

    user = await create_user_async("pref-owner", "pref@example.io")
    await federation.link_external_identity_async(user, "keycloak", PLAIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, PLAIN_SUB, name="Owner")
        client.get("/")
        token = client.cookies.get("csrf_token")

        response = client.post(
            "/account/preferences",
            data={
                "locale": "zh-CN",
                "timezone": "Asia/Shanghai",
                "currency": "cny",
                "csrf_token": token,
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert client.cookies.get("RHOSOCIAL_LOCALE") == "zh-CN"
        stored = await get_preferences_async(user)
        assert (stored.locale, stored.timezone, stored.currency) == (
            "zh_CN",
            "Asia/Shanghai",
            "CNY",
        )


async def test_unknown_preference_values_are_rejected(db):
    user = await create_user_async("pref-owner", "pref@example.io")
    await federation.link_external_identity_async(user, "keycloak", PLAIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, PLAIN_SUB)
        client.get("/")
        token = client.cookies.get("csrf_token")

        response = client.post(
            "/account/preferences",
            data={
                "locale": "en",
                "timezone": "Mars/Olympus",
                "currency": "USD",
                "csrf_token": token,
            },
            follow_redirects=False,
        )

        assert response.status_code == 400
        assert "preference.invalid" in response.text


async def test_a_disabled_user_session_is_rejected_after_the_change(db):
    user = await create_user_async("disabled-owner", "disabled@example.io")
    await federation.link_external_identity_async(user, "keycloak", PLAIN_SUB)
    await update_user_profile_async(user.id, status="disabled")

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, PLAIN_SUB)
        response = client.get("/", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/auth/login"


async def test_a_social_handle_can_be_registered_from_the_account_page(db):
    from rhosocial.user_app.contacts import AsyncUserSocialAccount

    user = await create_user_async("social-owner", "social@example.io")
    await federation.link_external_identity_async(user, "keycloak", PLAIN_SUB)

    app = create_web_app(_settings(), configure_models=False)
    with _client(app) as client:
        _login(client, PLAIN_SUB)
        page = client.get("/")
        assert "Social accounts" in page.text or "社交账号" in page.text
        token = client.cookies.get("csrf_token")

        response = client.post(
            "/account/social",
            data={
                "provider": "github",
                "handle": "social-owner",
                "display_name": "Social Owner",
                "csrf_token": token,
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        rows = await AsyncUserSocialAccount.query().all()
        assert [(row.provider, row.handle) for row in rows] == [
            ("github", "social-owner")
        ]

        rejected = client.post(
            "/account/social",
            data={
                "provider": "myspace",
                "handle": "owner",
                "csrf_token": token,
            },
            follow_redirects=False,
        )
        assert rejected.status_code == 400
        assert "social.invalid" in rejected.text
