# tests/user_app/test_local_web.py
"""The local web shell: password sign-in, durable sessions and self-service."""

from __future__ import annotations

import re

from rhosocial.user.app.local.auth import (
    list_user_access_tokens_async,
    list_user_sessions_async,
    revoke_session_by_id_async,
)
from rhosocial.user.app.local.profile import user_info_async

ADMIN_PASSWORD = "correct horse battery"
ALICE_PASSWORD = "alice password"


def _csrf(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match, html[:400]
    return match.group(1)


async def _sign_in(client, username: str = "admin", password: str = ADMIN_PASSWORD):
    page = await client.get("/auth/login")
    response = await client.post(
        "/auth/login",
        data={
            "identifier": username,
            "password": password,
            "csrf_token": _csrf(page.text),
            "next": "/",
        },
        follow_redirects=False,
    )
    return response


async def test_anonymous_visitors_are_sent_to_sign_in(db, client):
    home = await client.get("/", follow_redirects=False)
    me = await client.get("/me")

    assert home.status_code == 303
    assert home.headers["location"] == "/auth/login"
    assert me.status_code == 401
    assert me.json()["code"] == "auth.session_invalid"


async def test_wrong_credentials_are_generic(db, admin, client):
    page = await client.get("/auth/login")
    token = _csrf(page.text)

    known = await client.post(
        "/auth/login",
        data={"identifier": "admin", "password": "wrong", "csrf_token": token},
    )
    unknown = await client.post(
        "/auth/login",
        data={"identifier": "nobody", "password": "wrong", "csrf_token": token},
    )

    assert known.status_code == unknown.status_code == 401
    assert "Incorrect username or password." in known.text
    assert "Incorrect username or password." in unknown.text


async def test_open_redirects_are_refused(db, admin, client):
    page = await client.get("/auth/login", params={"next": "//evil.example"})
    assert 'name="next" value="/"' in page.text

    response = await client.post(
        "/auth/login",
        data={
            "identifier": "admin",
            "password": ADMIN_PASSWORD,
            "csrf_token": _csrf(page.text),
            "next": "/\\evil.example",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/"


async def test_login_and_logout_use_server_side_sessions(db, admin, client):
    signed_in = await _sign_in(client)
    assert signed_in.status_code == 303
    assert client.cookies.get("RHOSOCIAL_SESSION")

    home = await client.get("/")
    assert home.status_code == 200
    assert "admin@example.com" in home.text
    me = await client.get("/me")
    assert me.status_code == 200
    assert me.json()["subject"] == str(admin.id)

    token = _csrf(home.text)
    signed_out = await client.post(
        "/auth/logout", data={"csrf_token": token}, follow_redirects=False
    )
    assert signed_out.status_code == 303
    after = await client.get("/", follow_redirects=False)
    assert after.status_code == 303


async def test_logout_requires_a_post(db, client):
    response = await client.get("/auth/logout")
    assert response.status_code == 405
    assert "http.post_required" in response.text


async def test_csrf_is_required_for_writes(db, admin, client):
    await _sign_in(client)

    response = await client.post("/account/profile", data={"username": "renamed"})
    assert response.status_code == 403
    assert "auth.csrf_invalid" in response.text


async def test_a_revoked_session_is_refused_on_the_next_request(db, admin, client):
    await _sign_in(client)
    sessions = await list_user_sessions_async(admin.id)
    assert await revoke_session_by_id_async(sessions[0].id, user_id=admin.id)

    after = await client.get("/", follow_redirects=False)
    assert after.status_code == 303
    assert after.headers["location"] == "/auth/login"


async def test_a_disabled_account_loses_access_immediately(db, admin, client):
    await _sign_in(client)
    info = await user_info_async(admin)
    info.status = "disabled"
    await info.save()

    after = await client.get("/", follow_redirects=False)
    assert after.status_code == 303
    assert after.headers["location"] == "/auth/login"


async def test_admin_pages_need_a_permission(db, seeded, client):
    signed_in = await _sign_in(client, "alice", ALICE_PASSWORD)
    assert signed_in.status_code == 303

    response = await client.get("/admin/users")
    assert response.status_code == 403
    assert "permission.missing" in response.text


async def test_an_admin_can_read_the_management_pages(db, admin, client):
    await _sign_in(client)

    for path in (
        "/admin/users",
        f"/admin/users/{admin.id}",
        "/admin/groups",
        "/admin/roles",
        "/admin/audits",
    ):
        response = await client.get(path)
        assert response.status_code == 200, (path, response.text[:300])


async def test_access_tokens_require_step_up_and_can_be_revoked(db, admin, client):
    await _sign_in(client)
    tokens_page = await client.get("/account/tokens")
    token = _csrf(tokens_page.text)

    refused = await client.post(
        "/account/tokens", data={"name": "ci", "csrf_token": token}
    )
    assert refused.status_code == 403
    assert "auth.step_up_required" in refused.text

    step_up = await client.post(
        "/auth/step-up",
        data={
            "password": ADMIN_PASSWORD,
            "csrf_token": token,
            "next": "/account/tokens",
        },
        follow_redirects=False,
    )
    assert step_up.status_code == 303

    created = await client.post(
        "/account/tokens",
        data={"name": "ci", "scopes": "user.read", "csrf_token": token},
    )
    assert created.status_code == 200
    assert "rs_t_" in created.text

    listed = await list_user_access_tokens_async(admin.id)
    assert [row.name for row in listed] == ["ci"]
    revoked = await client.post(
        f"/account/tokens/{listed[0].id}/revoke",
        data={"csrf_token": _csrf(created.text)},
        follow_redirects=False,
    )
    assert revoked.status_code == 303
    assert await list_user_access_tokens_async(admin.id) == []
