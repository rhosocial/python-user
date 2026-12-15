# src/rhosocial/user_app/web.py
"""The default user application's web shell: Keycloak login + session pages.

Two responsibilities, both adapter work:

* **Login** -- authorization code + PKCE against Keycloak, then a signed
  session cookie. The application never sees a password.
* **First login (JIT)** -- resolve ``(keycloak, sub)`` to a local user; create
  the identity row and the external-identity link on first sight, exactly as
  the "business identity lives here, credentials live in Keycloak" split says.

The REST shell is mounted on the same ASGI app, so one process serves both.
Management pages come next; this module deliberately starts with a dashboard
and the login/logout routes so the session contract is testable on its own.
"""

from __future__ import annotations

import asyncio
import html
import os
import sys
import time
from contextlib import asynccontextmanager
from typing import Any, Awaitable, Callable, Mapping, Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from rhosocial.agentplane.security.csrf.base import CsrfConfig, check, cookie_header

from rhosocial.user.identity import federation
from rhosocial.user.identity.profile import (
    create_user_async,
    find_by_email_async,
    find_by_username_async,
    user_info_async,
)
from rhosocial.user.management import (
    add_group_member_async,
    assign_role_async,
    create_group_async,
    get_user_async,
    list_group_members_async,
    list_group_roles_async,
    list_groups_async,
    list_permission_audits_async,
    list_roles_async,
    list_user_groups_async,
    list_user_identities_async,
    list_user_roles_async,
    list_users_async,
    remove_group_member_async,
    update_user_profile_async,
)
from rhosocial.user.rbac.checker import AsyncPermissionChecker

from .app import build_application
from .bootstrap import configure_async_models
from .oidc import (
    KeycloakOidcClient,
    OidcConfig,
    OidcError,
    new_code_verifier,
    new_nonce,
    new_state,
)
from .serve import settings_from_environment
from .session import decode_flow, decode_session, encode_flow, encode_session
from .settings import Settings

FLOW_COOKIE_SUFFIX = "_flow"
FLOW_TTL_SECONDS = 600

#: Injected in tests: ``claims -> local user``.
UserSync = Callable[[Mapping[str, Any]], Awaitable[Any]]


class LoginRefused(Exception):
    """The local account exists but may not sign in (e.g. it is disabled)."""


def _oidc_from_settings(settings: Settings) -> Optional[KeycloakOidcClient]:
    if not settings.oidc_issuer or not settings.oidc_client_id:
        return None
    redirect = settings.oidc_redirect_uri
    if not redirect:
        if not settings.trusted_domains:
            raise ValueError(
                "oidc_redirect_uri is required when no trusted domain names the host"
            )
        redirect = f"https://{settings.trusted_domains[0]}/auth/callback"
    if not settings.session_secret:
        raise ValueError("session_secret is required when OIDC login is configured")
    return KeycloakOidcClient(
        OidcConfig(
            issuer=settings.oidc_issuer,
            client_id=settings.oidc_client_id,
            client_secret=settings.oidc_client_secret,
            redirect_uri=redirect,
            scopes=settings.oidc_scopes,
        )
    )


async def _refuse_if_disabled(user: Any) -> Any:
    info = await user_info_async(user)
    if info is not None and info.status == "disabled":
        raise LoginRefused(f"user {user.id} is disabled")
    return user


async def _ensure_local_user(claims: Mapping[str, Any]) -> Any:
    """Resolve ``(keycloak, sub)`` to a local user, creating it on first sight."""
    subject = str(claims.get("sub") or "")
    if not subject:
        raise ValueError("the ID token has no subject")
    existing = await federation.find_user_by_external_identity_async(
        federation.PROVIDER_KEYCLOAK, subject
    )
    if existing is not None:
        return await _refuse_if_disabled(existing)

    username = str(
        claims.get("preferred_username") or claims.get("email") or f"kc-{subject[:16]}"
    )
    email = str(claims.get("email") or f"{subject}@keycloak.invalid")
    display_name = claims.get("name")

    user = await find_by_username_async(username) or await find_by_email_async(email)
    if user is None:
        try:
            user = await create_user_async(
                username,
                email,
                display_name=str(display_name) if display_name else None,
            )
        except Exception:
            # A concurrent first login may have won the unique username/email;
            # recover by reading it back rather than failing the callback.
            user = await find_by_username_async(username) or await find_by_email_async(email)
            if user is None:
                raise
    try:
        await federation.link_external_identity_async(
            user,
            federation.PROVIDER_KEYCLOAK,
            subject,
            display_name=str(display_name) if display_name else None,
        )
    except ValueError:
        linked = await federation.find_user_by_external_identity_async(
            federation.PROVIDER_KEYCLOAK, subject
        )
        if linked is None:
            raise
        user = linked
    return await _refuse_if_disabled(user)


def _layout(title: str, body: str, *, user: Any = None) -> str:
    """One small SSR frame; pages are server-rendered tables and forms."""
    who = ""
    if user is not None:
        who = (
            "<span class=\"who\">"
            f"{html.escape(str(getattr(user, 'id', '')))}"
            "</span> <a href=\"/auth/logout\">Sign out</a>"
        )
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(title)}</title>"
        "<style>"
        "body{font:14px system-ui,sans-serif;margin:2rem;max-width:60rem}"
        "table{border-collapse:collapse;width:100%;margin:1rem 0}"
        "th,td{border-bottom:1px solid #ddd;padding:.35rem .5rem;text-align:left}"
        "nav a{margin-right:.8rem}code{background:#f4f4f4;padding:0 .2rem}"
        ".who{color:#666;margin-right:.8rem}"
        "</style></head><body>"
        "<nav><a href=\"/\">Home</a><a href=\"/admin/users\">Users</a>"
        "<a href=\"/admin/groups\">Groups</a><a href=\"/admin/roles\">Roles</a>"
        "<a href=\"/admin/audits\">Audits</a>"
        f"<span style=\"float:right\">{who}</span></nav>"
        f"<h1>{html.escape(title)}</h1>{body}</body></html>"
    )


def _table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    head = "".join(f"<th>{html.escape(name)}</th>" for name in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def create_web_app(
    settings: Settings,
    *,
    oidc_client: Optional[KeycloakOidcClient] = None,
    configure_models: bool = True,
    user_sync: Optional[UserSync] = None,
) -> FastAPI:
    """Assemble the web app (login + dashboard + the REST shell)."""
    application = build_application(settings)
    oidc = oidc_client if oidc_client is not None else _oidc_from_settings(settings)
    ensure_user: UserSync = user_sync or _ensure_local_user

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if configure_models:
            await configure_async_models(settings.connection)
        try:
            yield
        finally:
            if oidc is not None:
                await oidc.aclose()

    app = FastAPI(title="rhosocial-user", lifespan=lifespan)
    # Probes are useful for a deployment and do not depend on a session.
    application.mount_rest(app)

    def _session(request: Request) -> Optional[dict[str, Any]]:
        return decode_session(
            request.cookies.get(settings.session_cookie, ""), settings.session_secret
        )

    def _error(message: str, status: int = 401) -> HTMLResponse:
        return HTMLResponse(
            "<!doctype html><title>rhosocial user</title>"
            f"<h1>Sign-in failed</h1><p>{html.escape(message)}</p>",
            status_code=status,
        )

    csrf = CsrfConfig(secure=settings.session_secure)
    checker = AsyncPermissionChecker()

    async def _current_user(request: Request) -> Any:
        payload = _session(request)
        if payload is None:
            return None
        return await federation.find_user_by_external_identity_async(
            federation.PROVIDER_KEYCLOAK, str(payload["sub"])
        )

    def _forbidden(message: str) -> HTMLResponse:
        return HTMLResponse(
            _layout("Forbidden", f"<p>{html.escape(message)}</p>"),
            status_code=403,
        )

    async def _guard(request: Request, action: str, resource: str):
        user = await _current_user(request)
        if user is None:
            return None, RedirectResponse("/auth/login", status_code=303)
        if not await checker.can(user, action, resource):
            return None, _forbidden(f"missing permission {resource}:{action}")
        return user, None

    def _page(
        title: str, body: str, actor: Any, *, token: Optional[str] = None
    ) -> HTMLResponse:
        headers = {"set-cookie": cookie_header(csrf, token)} if token else {}
        return HTMLResponse(_layout(title, body, user=actor), headers=headers)

    async def _can_manage_group(actor: Any, group_id: int) -> bool:
        if await checker.can(actor, "write", "user.groups"):
            return True
        if await checker.can(actor, "admin", "user.groups"):
            return await checker.can_via_relation(
                "user", str(actor.id), "admin", "group", str(group_id)
            )
        return False

    @app.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request) -> Response:
        payload = _session(request)
        if payload is None:
            return RedirectResponse("/auth/login", status_code=303)
        try:
            user = await _current_user(request)
        except Exception:  # noqa: BLE001 - a missing local link must not 500 the page
            user = None
        name = html.escape(str(payload.get("name") or payload.get("sub") or ""))
        email = html.escape(str(payload.get("email") or ""))
        body = (
            f"<p>Signed in as <strong>{name}</strong> ({email}).</p>"
            "<p><a href=\"/admin/users\">Manage users, groups, roles and audits</a></p>"
        )
        return HTMLResponse(_layout("rhosocial user", body, user=user))

    @app.get("/me")
    async def me(request: Request) -> Response:
        payload = _session(request)
        if payload is None:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return JSONResponse(
            {
                "subject": payload.get("sub"),
                "name": payload.get("name"),
                "email": payload.get("email"),
                "expires_at": payload.get("exp"),
            }
        )

    @app.get("/admin")
    async def admin_index() -> Response:
        return RedirectResponse("/admin/users", status_code=303)

    @app.get("/admin/users", response_class=HTMLResponse)
    async def admin_users(request: Request) -> Response:
        actor, denied = await _guard(request, "read", "user.users")
        if denied is not None:
            return denied
        rows = await list_users_async(limit=200)
        body = _table(
            ("id", "username", "email", "status"),
            tuple(
                (
                    str(row["id"]),
                    f'<a href="/admin/users/{row["id"]}">{html.escape(str(row["username"]))}</a>',
                    html.escape(str(row["email"] or "")),
                    html.escape(str(row["status"] or "")),
                )
                for row in rows
            ),
        )
        return HTMLResponse(_layout("Users", body, user=actor))

    @app.get("/admin/users/{user_id}", response_class=HTMLResponse)
    async def admin_user(request: Request, user_id: int) -> Response:
        actor, denied = await _guard(request, "read", "user.users")
        if denied is not None:
            return denied
        data = await get_user_async(user_id)
        if data is None:
            return HTMLResponse(
                _layout("Not found", f"<p>user {user_id} not found</p>"),
                status_code=404,
            )
        roles = await list_user_roles_async(user_id)
        groups = await list_user_groups_async(user_id)
        identities = await list_user_identities_async(user_id)
        assignable = await list_roles_async(limit=200)

        role_rows = "".join(
            f"<li>{html.escape(str(role['name']))} (id={role['id']})</li>" for role in roles
        ) or "<li>(none)</li>"
        group_rows = "".join(
            f"<li>{html.escape(str(group['name']))} (id={group['id']})</li>"
            for group in groups
        ) or "<li>(none)</li>"
        identity_rows = "".join(
            f"<li>{html.escape(str(item['provider']))}/"
            f"{html.escape(str(item['subject']))}</li>"
            for item in identities
        ) or "<li>(none)</li>"
        options = "".join(
            f'<option value="{role["id"]}">{html.escape(str(role["name"]))}</option>'
            for role in assignable
        )
        token = csrf.issue()
        can_write = await checker.can(actor, "write", "user.users")
        profile_form = ""
        if can_write:
            status = str(data["status"] or "active")
            active = " selected" if status == "active" else ""
            disabled = " selected" if status == "disabled" else ""
            profile_form = (
                "<h2>Profile</h2>"
                f"<form method=\"post\" action=\"/admin/users/{user_id}/profile\">"
                f"<input type=\"hidden\" name=\"{csrf.form_field}\" value=\"{token}\">"
                "username <input name=\"username\" "
                f"value=\"{html.escape(str(data['username'] or ''))}\"> "
                "email <input name=\"email\" "
                f"value=\"{html.escape(str(data['email'] or ''))}\"> "
                "display name <input name=\"display_name\" "
                f"value=\"{html.escape(str(data['display_name'] or ''))}\"> "
                "status <select name=\"status\">"
                f"<option value=\"active\"{active}>active</option>"
                f"<option value=\"disabled\"{disabled}>disabled</option>"
                "</select> <button type=\"submit\">Save</button></form>"
            )
        body = (
            profile_form
            + f"<h2>Roles</h2><ul>{role_rows}</ul>"
            "<h2>Assign a role</h2>"
            f"<form method=\"post\" action=\"/admin/users/{user_id}/roles\">"
            f"<input type=\"hidden\" name=\"{csrf.form_field}\" value=\"{token}\">"
            f"<select name=\"role_id\">{options}</select> "
            "<button type=\"submit\">Assign</button></form>"
            f"<h2>Groups</h2><ul>{group_rows}</ul>"
            f"<h2>External identities</h2><ul>{identity_rows}</ul>"
        )
        return _page(f"User {user_id}", body, actor, token=token)

    @app.post("/admin/users/{user_id}/roles")
    async def admin_assign_role(request: Request, user_id: int) -> Response:
        actor, denied = await _guard(request, "write", "user.roles")
        if denied is not None:
            return denied
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _forbidden("the CSRF token is missing or mismatched")
        try:
            role_id = int(form.get("role_id", ""))
        except ValueError:
            return _forbidden("role_id must be an integer")
        try:
            await assign_role_async(user_id, role_id)
        except LookupError as exc:
            return _forbidden(str(exc))
        return RedirectResponse(f"/admin/users/{user_id}", status_code=303)

    @app.post("/admin/users/{user_id}/profile")
    async def admin_update_profile(request: Request, user_id: int) -> Response:
        actor, denied = await _guard(request, "write", "user.users")
        if denied is not None:
            return denied
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _forbidden("the CSRF token is missing or mismatched")
        try:
            await update_user_profile_async(
                user_id,
                username=form.get("username") or None,
                email=form.get("email") or None,
                display_name=form.get("display_name", ""),
                status=form.get("status") or None,
            )
        except (LookupError, ValueError) as exc:
            return _forbidden(str(exc))
        return RedirectResponse(f"/admin/users/{user_id}", status_code=303)

    @app.get("/admin/groups", response_class=HTMLResponse)
    async def admin_groups(request: Request) -> Response:
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        rows = await list_groups_async(limit=200)
        body = _table(
            ("id", "name", "parent_id"),
            tuple(
                (
                    str(row["id"]),
                    f'<a href="/admin/groups/{row["id"]}">{html.escape(str(row["name"]))}</a>',
                    str(row["parent_id"] if row["parent_id"] is not None else ""),
                )
                for row in rows
            ),
        )
        token = csrf.issue()
        if await checker.can(actor, "write", "user.groups"):
            body += (
                "<h2>Create a group</h2>"
                "<form method=\"post\" action=\"/admin/groups\">"
                f"<input type=\"hidden\" name=\"{csrf.form_field}\" value=\"{token}\">"
                "name <input name=\"name\"> parent id "
                "<input name=\"parent_id\" size=\"6\"> "
                "<button type=\"submit\">Create</button></form>"
            )
        return _page("Groups", body, actor, token=token)

    @app.post("/admin/groups")
    async def admin_create_group(request: Request) -> Response:
        actor, denied = await _guard(request, "write", "user.groups")
        if denied is not None:
            return denied
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _forbidden("the CSRF token is missing or mismatched")
        parent = form.get("parent_id") or None
        try:
            await create_group_async(
                form.get("name", "").strip(),
                int(parent) if parent else None,
            )
        except (LookupError, ValueError) as exc:
            return _forbidden(str(exc))
        return RedirectResponse("/admin/groups", status_code=303)

    @app.get("/admin/groups/{group_id}", response_class=HTMLResponse)
    async def admin_group(request: Request, group_id: int) -> Response:
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        members = await list_group_members_async(group_id)
        roles = await list_group_roles_async(group_id)
        member_rows = _table(
            ("id", "username", "email"),
            tuple(
                (
                    str(row["id"]),
                    html.escape(str(row["username"])),
                    html.escape(str(row["email"] or "")),
                )
                for row in members
            ),
        )
        role_rows = "".join(
            f"<li>{html.escape(str(role['name']))} (id={role['id']})</li>" for role in roles
        ) or "<li>(none)</li>"
        token = csrf.issue()
        manageable = await _can_manage_group(actor, group_id)
        manage_block = ""
        if manageable:
            users = await list_users_async(limit=500)
            options = "".join(
                f'<option value="{row["id"]}">'
                f'{html.escape(str(row["username"] or row["id"]))}</option>'
                for row in users
            )
            remove_forms = "".join(
                f"<form method=\"post\" style=\"display:inline\" "
                f"action=\"/admin/groups/{group_id}/members/{row['id']}/remove\">"
                f"<input type=\"hidden\" name=\"{csrf.form_field}\" value=\"{token}\">"
                "<button type=\"submit\">remove</button></form> "
                for row in members
            )
            manage_block = (
                "<h2>Add a member</h2>"
                f"<form method=\"post\" action=\"/admin/groups/{group_id}/members\">"
                f"<input type=\"hidden\" name=\"{csrf.form_field}\" value=\"{token}\">"
                f"<select name=\"user_id\">{options}</select> "
                "<button type=\"submit\">Add</button></form>"
                f"<p>Remove: {remove_forms or '(no members)'}</p>"
            )
        body = (
            f"<h2>Members</h2>{member_rows}{manage_block}"
            f"<h2>Roles</h2><ul>{role_rows}</ul>"
        )
        return _page(f"Group {group_id}", body, actor, token=token)

    @app.post("/admin/groups/{group_id}/members")
    async def admin_add_member(request: Request, group_id: int) -> Response:
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        if not await _can_manage_group(actor, group_id):
            return _forbidden("missing permission to administer this group")
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _forbidden("the CSRF token is missing or mismatched")
        try:
            user_id = int(form.get("user_id", ""))
            await add_group_member_async(user_id, group_id)
        except (LookupError, ValueError) as exc:
            return _forbidden(str(exc))
        return RedirectResponse(f"/admin/groups/{group_id}", status_code=303)

    @app.post("/admin/groups/{group_id}/members/{user_id}/remove")
    async def admin_remove_member(
        request: Request, group_id: int, user_id: int
    ) -> Response:
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        if not await _can_manage_group(actor, group_id):
            return _forbidden("missing permission to administer this group")
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _forbidden("the CSRF token is missing or mismatched")
        await remove_group_member_async(user_id, group_id)
        return RedirectResponse(f"/admin/groups/{group_id}", status_code=303)

    @app.get("/admin/roles", response_class=HTMLResponse)
    async def admin_roles(request: Request) -> Response:
        actor, denied = await _guard(request, "read", "user.roles")
        if denied is not None:
            return denied
        roles = await list_roles_async(limit=200)
        rows = tuple(
            (
                str(role["id"]),
                html.escape(str(role["name"])),
                html.escape(str(role["description"] or "")),
                html.escape(", ".join(str(p["name"]) for p in role["permissions"])),
            )
            for role in roles
        )
        body = _table(("id", "name", "description", "permissions"), rows)
        return HTMLResponse(_layout("Roles", body, user=actor))

    @app.get("/admin/audits", response_class=HTMLResponse)
    async def admin_audits(request: Request) -> Response:
        actor, denied = await _guard(request, "read", "user.audits")
        if denied is not None:
            return denied
        audits = await list_permission_audits_async(limit=200)
        rows = tuple(
            (
                str(item["id"]),
                str(item["user_id"]),
                html.escape(str(item["action"])),
                html.escape(str(item["resource"])),
                "allow" if item["allowed"] else "deny",
                html.escape(str(item["reason"] or "")),
            )
            for item in audits
        )
        body = _table(("id", "user", "action", "resource", "decision", "reason"), rows)
        return HTMLResponse(_layout("Audits", body, user=actor))

    @app.get("/auth/login")
    async def login() -> Response:
        if oidc is None:
            return _error("OIDC login is not configured", status=503)
        state, nonce, verifier = new_state(), new_nonce(), new_code_verifier()
        url = await oidc.authorization_url(
            state=state, nonce=nonce, code_verifier=verifier
        )
        response = RedirectResponse(url, status_code=303)
        response.set_cookie(
            settings.session_cookie + FLOW_COOKIE_SUFFIX,
            encode_flow(
                state=state,
                nonce=nonce,
                code_verifier=verifier,
                secret=settings.session_secret,
                ttl_seconds=FLOW_TTL_SECONDS,
            ),
            max_age=FLOW_TTL_SECONDS,
            httponly=True,
            secure=settings.session_secure,
            samesite="lax",
            path="/auth",
        )
        return response

    @app.get("/auth/callback")
    async def callback(
        request: Request,
        code: Optional[str] = None,
        state: Optional[str] = None,
        error: Optional[str] = None,
    ) -> Response:
        if error:
            return _error(f"the provider refused the login: {error}")
        if not code or not state:
            return _error("the callback is missing code or state", status=400)
        flow = decode_flow(
            request.cookies.get(settings.session_cookie + FLOW_COOKIE_SUFFIX, ""),
            settings.session_secret,
        )
        if flow is None or flow.get("state") != state:
            return _error("the login state is invalid or expired", status=400)
        if oidc is None:
            return _error("OIDC login is not configured", status=503)
        try:
            result = await oidc.exchange(
                code=code, code_verifier=str(flow["verifier"])
            )
        except OidcError as exc:
            return _error(str(exc))
        if result.claims.get("nonce") != flow.get("nonce"):
            return _error("the ID token nonce does not match this login")

        try:
            await ensure_user(result.claims)
        except LoginRefused as exc:
            return _error(str(exc), status=403)
        except Exception as exc:  # noqa: BLE001 - a failed JIT must not 500
            return _error(f"could not create the local user: {exc}", status=500)

        response = RedirectResponse("/", status_code=303)
        response.delete_cookie(
            settings.session_cookie + FLOW_COOKIE_SUFFIX, path="/auth"
        )
        response.set_cookie(
            settings.session_cookie,
            encode_session(
                subject=result.subject,
                secret=settings.session_secret,
                ttl_seconds=settings.session_ttl_seconds,
                name=str(result.claims.get("name") or ""),
                email=str(result.claims.get("email") or ""),
            ),
            max_age=settings.session_ttl_seconds,
            httponly=True,
            secure=settings.session_secure,
            samesite="lax",
            path="/",
        )
        if result.access_token:
            expires = result.claims.get("exp")
            max_age = max(
                0,
                int(expires) - int(time.time())
                if isinstance(expires, (int, float))
                else settings.session_ttl_seconds,
            )
            response.set_cookie(
                settings.access_cookie,
                result.access_token,
                max_age=max_age,
                httponly=True,
                secure=settings.session_secure,
                samesite="lax",
                path="/",
            )
        return response

    @app.get("/auth/logout")
    async def logout() -> Response:
        response = RedirectResponse("/auth/login", status_code=303)
        response.delete_cookie(settings.session_cookie, path="/")
        response.delete_cookie(settings.access_cookie, path="/")
        return response

    return app


def from_environment() -> FastAPI:
    """Zero-argument factory for uvicorn: settings come from ``USER_*``."""
    return create_web_app(settings_from_environment())


def run(host: str | None = None, port: int | None = None) -> None:
    """Run the app on a loop psycopg accepts (Windows needs SelectorEventLoop)."""
    import uvicorn

    host = host or os.environ.get("USER_APP_HOST", "0.0.0.0")
    port = port or int(os.environ.get("USER_APP_PORT", "8000"))
    if sys.platform == "win32":
        # uvicorn's default Windows loop is Proactor; psycopg's async driver
        # refuses it. Own the loop instead of relying on a policy override.
        loop = asyncio.SelectorEventLoop()
        asyncio.set_event_loop(loop)
        config = uvicorn.Config(
            "rhosocial.user_app.web:from_environment",
            factory=True,
            host=host,
            port=port,
        )
        server = uvicorn.Server(config)
        try:
            loop.run_until_complete(server.serve())
        finally:
            loop.close()
        return
    uvicorn.run(
        "rhosocial.user_app.web:from_environment",
        factory=True,
        host=host,
        port=port,
    )


if __name__ == "__main__":
    run()


__all__ = ["create_web_app", "from_environment", "run"]
