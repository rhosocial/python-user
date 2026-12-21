# src/rhosocial/user/app/local/web.py
"""The local identity system's web shell: password sign-in and self-service.

Everything here is self-contained: it uses only public ``rhosocial.user``
APIs, the local application's models and the optional web stack declared by
the ``local`` extra. Sessions and personal access tokens are durable rows
stored by SHA-256 digest; revocation and account disabling are visible on the
very next request.
"""

from __future__ import annotations

import inspect
import logging
import os
import secrets
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from rhosocial.user.app.local.auth import (
    AccountDisabledError,
    InvalidCredentialsError,
    LoginThrottledError,
    PasswordPolicyError,
    authenticate_access_token_async,
    authenticate_session_async,
    change_password_async,
    create_access_token_async,
    elevate_session_async,
    hash_token,
    is_elevated,
    list_user_access_tokens_async,
    list_user_sessions_async,
    login_async,
    revoke_access_token_async,
    revoke_other_sessions_async,
    revoke_session_async,
    revoke_session_by_id_async,
)
from rhosocial.user.app.local.bootstrap import configure_async_models
from rhosocial.user.app.local.contacts import (
    SOCIAL_PROVIDERS,
    get_contact_async,
    get_sensitive_async,
    list_social_accounts_async,
    mask_national_id,
    register_social_account_async,
)
from rhosocial.user.app.local.csrf import CsrfConfig, check
from rhosocial.user.app.local.errors import DEFAULT_ERROR, ERROR_SPECS
from rhosocial.user.app.local.i18n import (
    DEFAULT_LOCALE,
    LOCALE_COOKIE,
    Locales,
    locale_tag,
    text_direction,
    translations,
)
from rhosocial.user.app.local.management import (
    add_group_member_async,
    assign_role_async,
    create_group_async,
    delete_group_async,
    delete_role_async,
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
    revoke_role_async,
    set_user_status_async,
    update_user_profile_async,
)
from rhosocial.user.app.local.preferences import (
    ensure_preferences_async,
    update_preferences_async,
)
from rhosocial.user.app.local.presentation import format_datetime_value
from rhosocial.user.app.local.profile import update_identity_async, user_info_async
from rhosocial.user.app.local.security_headers import SecurityHeaders
from rhosocial.user.app.local.settings import Settings
from rhosocial.user.rbac.checker import AsyncPermissionChecker

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"

logger = logging.getLogger(__name__)


def _safe_next(settings: Settings, value: str) -> str:
    """Allow a local path or an absolute URL on a trusted host."""
    candidate = (value or "").strip()
    if not candidate:
        return "/"
    if (
        candidate.startswith("/")
        and not candidate.startswith("//")
        and "\\" not in candidate
        and "\r" not in candidate
        and "\n" not in candidate
    ):
        return candidate
    parsed = urlsplit(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "/"
    if parsed.username or parsed.password:
        return "/"
    hosts = set()
    for domain in settings.trusted_domains:
        host = urlsplit(domain if "://" in domain else f"//{domain}").hostname
        if host:
            hosts.add(host.lower())
    return candidate if parsed.hostname.lower() in hosts else "/"


def create_web_app(settings: Settings, *, configure_models: bool = True) -> FastAPI:
    """Assemble the local identity app: sign-in, self-service and admin."""
    if settings.identity_system != "local":
        raise ValueError("local application only supports identity_system='local'")
    policy = Locales.policy(settings)

    #: One Jinja environment per locale so each carries its own gettext
    #: catalogue. It lives with this application instance, not at module level.
    templates_by_locale: dict[str, Jinja2Templates] = {}

    def _templates_for(locale: str) -> Jinja2Templates:
        template_set = templates_by_locale.get(locale)
        if template_set is None:
            template_set = Jinja2Templates(directory=str(TEMPLATES_DIR))
            template_set.env.add_extension("jinja2.ext.i18n")
            template_set.env.install_gettext_translations(
                translations(locale), newstyle=True
            )
            template_set.env.globals["text_direction"] = text_direction
            template_set.env.filters["format_datetime"] = (
                lambda value: format_datetime_value(value, locale=locale)
            )
            templates_by_locale[locale] = template_set
        return template_set

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        backend = None
        if configure_models:
            backend = await configure_async_models(settings.connection)
        try:
            yield
        finally:
            if backend is not None:
                closed = backend.disconnect()
                if inspect.isawaitable(closed):
                    await closed

    app = FastAPI(title="rhosocial-user", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.add_middleware(SecurityHeaders)

    @app.middleware("http")
    async def locale_middleware(request: Request, call_next):
        locale = policy.catalog(
            policy.resolve(
                cookie=request.cookies.get(LOCALE_COOKIE),
                accept_language=request.headers.get("accept-language"),
            )
        )
        request.state.locale = locale
        request.state.locale_policy = policy
        request.state.translations = translations(locale)
        return await call_next(request)

    csrf = CsrfConfig(
        cookie_name=settings.csrf_cookie,
        secure=settings.session_secure,
    )
    checker = AsyncPermissionChecker(ttl_seconds=0)

    def _locale(request: Request) -> str:
        return getattr(request.state, "locale", DEFAULT_LOCALE)

    def _t(request: Request, message: str, **values: Any) -> str:
        text = translations(_locale(request)).gettext(message)
        return text % values if values else text

    def _error(
        request: Request,
        code: str,
        *,
        status: int | None = None,
        **params: Any,
    ) -> HTMLResponse:
        locale = _locale(request)
        spec = ERROR_SPECS.get(code, ERROR_SPECS[DEFAULT_ERROR])
        if code == DEFAULT_ERROR or code not in ERROR_SPECS:
            params.setdefault("request_id", uuid.uuid4().hex[:8])
        gettext = translations(locale).gettext
        message = gettext(spec.message)
        if params:
            message = message % params
        extra: dict[str, Any] = {}
        if code == "auth.step_up_required":
            extra["action_url"] = "/auth/step-up"
            extra["action_label"] = gettext("Confirm password")
        return _templates_for(locale).TemplateResponse(
            request=request,
            name="error.html",
            context={
                "title": gettext(spec.title),
                "message": message,
                "error_code": code,
                "actor": None,
                "account": None,
                "section": "",
                "locale": locale,
                "can_admin": False,
                "elevated": False,
                "token": "",
                "csrf_field": csrf.form_field,
                **extra,
            },
            status_code=status or spec.status,
        )

    async def _form(request: Request) -> dict[str, str]:
        form = await request.form()
        return {key: str(value) for key, value in form.items()}

    def _cookie_kwargs() -> dict[str, Any]:
        return {
            "httponly": True,
            "secure": settings.session_secure,
            "samesite": "lax",
            "path": "/",
            "domain": settings.cookie_domain or None,
        }

    async def _current(request: Request):
        raw = request.cookies.get(settings.session_cookie)
        if not raw:
            return None
        return await authenticate_session_async(raw)

    async def _bearer(request: Request):
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            return None
        raw = header[7:].strip()
        if not raw:
            return None
        return await authenticate_access_token_async(raw)

    async def _can_admin(user: Any) -> bool:
        for resource in ("user.users", "user.groups", "user.roles", "user.audits"):
            if await checker.can(user, "read", resource):
                return True
        return False

    async def _csrf_token(auth) -> str:
        raw = secrets.token_urlsafe(32)
        auth.session.csrf_hash = hash_token(raw)
        await auth.session.save()
        return raw

    async def _page(
        request: Request,
        title: str,
        template: str,
        auth,
        *,
        section: str = "",
        can_admin: Optional[bool] = None,
        **context: Any,
    ) -> HTMLResponse:
        user = auth.user
        token = request.cookies.get(settings.csrf_cookie)
        if not token or not secrets.compare_digest(
            hash_token(token), auth.session.csrf_hash
        ):
            token = await _csrf_token(auth)
        info = await user_info_async(user)
        account = {
            "id": user.id,
            "subject": str(user.id),
            "username": info.username if info is not None else None,
            "email": info.email if info is not None else None,
            "display_name": info.display_name if info is not None else None,
            "name": info.display_name if info is not None else None,
            "status": info.status if info is not None else None,
        }
        if can_admin is None:
            can_admin = await _can_admin(user)
        locale = _locale(request)
        context.update(
            title=title,
            actor=user,
            account=account,
            info=info,
            section=section,
            locale=locale,
            token=token,
            csrf_field=csrf.form_field,
            can_admin=can_admin,
            elevated=is_elevated(auth.session),
        )
        response = _templates_for(locale).TemplateResponse(
            request=request,
            name=template,
            context=context,
        )
        response.set_cookie(
            settings.csrf_cookie,
            token,
            max_age=365 * 24 * 3600,
            **_cookie_kwargs(),
        )
        return response

    def _anonymous_page(
        request: Request,
        title: str,
        template: str,
        *,
        token: str,
        **context: Any,
    ) -> HTMLResponse:
        locale = _locale(request)
        context.update(
            title=title,
            actor=None,
            account=None,
            info=None,
            section="",
            locale=locale,
            token=token,
            csrf_field=csrf.form_field,
            can_admin=False,
            elevated=False,
        )
        response = _templates_for(locale).TemplateResponse(
            request=request,
            name=template,
            context=context,
        )
        response.set_cookie(
            settings.csrf_cookie,
            token,
            max_age=24 * 3600,
            **_cookie_kwargs(),
        )
        return response

    async def _verify_csrf(request: Request, form: dict[str, str], auth=None) -> bool:
        cookie = request.cookies.get(csrf.cookie_name)
        header = request.headers.get(csrf.header_name)
        presented = form.get(csrf.form_field) or header
        if not check(
            csrf,
            method=request.method,
            cookie=cookie,
            form=form,
            header=header,
        ):
            return False
        if auth is not None:
            if not presented or not secrets.compare_digest(
                hash_token(presented), auth.session.csrf_hash
            ):
                return False
        return True

    def _guard_failure(request: Request):
        return RedirectResponse("/auth/login", status_code=303)

    async def _guard(
        request: Request,
        action: str,
        resource: str,
        *,
        need_step_up: bool = False,
    ):
        auth = await _current(request)
        if auth is None:
            return None, _guard_failure(request)
        if not await checker.can(auth.user, action, resource):
            return None, _error(
                request, "permission.missing", resource=resource, action=action
            )
        if need_step_up and not is_elevated(auth.session):
            return None, _error(request, "auth.step_up_required")
        return auth, None

    async def _can_manage_group(actor: Any, group_id: int) -> bool:
        if await checker.can(actor, "write", "user.groups"):
            return True
        if await checker.can(actor, "admin", "user.groups"):
            return await checker.can_via_relation(
                "user", str(actor.id), "admin", "group", str(group_id)
            )
        return False

    async def _overview(request: Request, auth) -> HTMLResponse:
        user = auth.user
        preferences = await ensure_preferences_async(user)
        contact = await get_contact_async(user)
        sensitive = await get_sensitive_async(user)
        social_accounts = await list_social_accounts_async(user)
        identities = await list_user_identities_async(user.id)
        sessions = await list_user_sessions_async(user.id)
        tokens = await list_user_access_tokens_async(user.id)
        return await _page(
            request,
            _t(request, "Overview"),
            "dashboard.html",
            auth,
            section="home",
            preferences=preferences,
            contact=contact,
            sensitive=sensitive,
            social_accounts=social_accounts,
            identities=identities,
            sessions=sessions,
            tokens=tokens,
            current_session=auth.session,
            current_session_id=auth.session.id,
            masked_national_id=mask_national_id(
                sensitive.national_id if sensitive else None
            ),
            social_providers=SOCIAL_PROVIDERS,
        )

    @app.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        return await _overview(request, auth)

    @app.get("/account", response_class=HTMLResponse)
    async def account_page(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        return await _overview(request, auth)

    @app.post("/account/profile")
    async def save_profile(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        username = form.get("username")
        email = form.get("email")
        display_name = form.get("display_name")
        try:
            if username is not None:
                username = username.strip() or None
            if email is not None:
                email = email.strip() or None
            await update_identity_async(
                auth.user,
                username=username,
                email=email,
                display_name=display_name,
            )
        except Exception as exc:  # noqa: BLE001 - uniqueness and shape errors
            logger.info("profile update rejected: %s", exc)
            return _error(request, "profile.invalid")
        return RedirectResponse("/account", status_code=303)

    @app.post("/account/password")
    async def save_password(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        current = form.get("current_password", "")
        new = form.get("new_password", "")
        confirm = form.get("confirm_password")
        if confirm is not None and confirm != new:
            return _error(request, "password.invalid")
        try:
            await change_password_async(
                auth.user,
                current,
                new,
                minimum_length=settings.password_min_length,
            )
        except InvalidCredentialsError:
            return _error(request, "password.invalid")
        except PasswordPolicyError:
            return _error(
                request,
                "password.too_short",
                minimum=settings.password_min_length,
            )
        except ValueError:
            return _error(
                request,
                "password.too_short",
                minimum=settings.password_min_length,
            )
        await revoke_other_sessions_async(auth.user.id, keep_session_id=auth.session.id)
        return RedirectResponse("/account", status_code=303)

    @app.post("/account/preferences")
    async def save_preferences(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            preferences = await update_preferences_async(
                auth.user,
                locale=form.get("locale") or None,
                timezone=form.get("timezone") or None,
                currency=form.get("currency") or None,
            )
        except ValueError as exc:
            logger.info("preference update rejected: %s", exc)
            return _error(request, "preference.invalid")
        response = RedirectResponse("/account", status_code=303)
        response.set_cookie(
            LOCALE_COOKIE,
            locale_tag(preferences.locale),
            max_age=365 * 24 * 3600,
            **_cookie_kwargs(),
        )
        return response

    @app.post("/account/social")
    async def save_social_account(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            await register_social_account_async(
                auth.user,
                form.get("provider", ""),
                form.get("handle", ""),
                display_name=form.get("display_name") or None,
            )
        except ValueError as exc:
            logger.info("social account registration rejected: %s", exc)
            return _error(request, "social.invalid")
        return RedirectResponse("/account", status_code=303)

    @app.get("/account/sessions", response_class=HTMLResponse)
    async def account_sessions(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        sessions = await list_user_sessions_async(auth.user.id)
        return await _page(
            request,
            _t(request, "Sessions"),
            "sessions.html",
            auth,
            section="sessions",
            sessions=sessions,
            current_session_id=auth.session.id,
        )

    @app.post("/account/sessions/{session_id}/revoke")
    async def revoke_account_session(request: Request, session_id: int) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        if not await revoke_session_by_id_async(session_id, user_id=auth.user.id):
            return _error(request, "session.unknown")
        if session_id == auth.session.id:
            response = RedirectResponse("/auth/signed-out", status_code=303)
            response.delete_cookie(
                settings.session_cookie,
                path="/",
                domain=settings.cookie_domain or None,
            )
            response.delete_cookie(
                settings.csrf_cookie,
                path="/",
                domain=settings.cookie_domain or None,
            )
            return response
        return RedirectResponse("/account/sessions", status_code=303)

    @app.post("/account/sessions/revoke-others")
    async def revoke_other_account_sessions(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        await revoke_other_sessions_async(auth.user.id, keep_session_id=auth.session.id)
        return RedirectResponse("/account/sessions", status_code=303)

    @app.get("/account/tokens", response_class=HTMLResponse)
    async def account_tokens(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        tokens = await list_user_access_tokens_async(auth.user.id)
        return await _page(
            request,
            _t(request, "Access tokens"),
            "tokens.html",
            auth,
            section="tokens",
            tokens=tokens,
        )

    @app.post("/account/tokens", response_class=HTMLResponse)
    async def create_account_token(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        if not is_elevated(auth.session):
            return _error(request, "auth.step_up_required")
        expires: Optional[int] = None
        raw_seconds = (form.get("expires_in_seconds") or "").strip()
        raw_days = (form.get("expires_in_days") or "").strip()
        try:
            if raw_seconds:
                expires = int(raw_seconds)
            elif raw_days:
                expires = int(float(raw_days) * 86400)
            elif settings.access_token_ttl_seconds > 0:
                expires = settings.access_token_ttl_seconds
        except ValueError:
            expires = None
        if expires is not None and expires <= 0:
            expires = None
        try:
            issued = await create_access_token_async(
                auth.user,
                form.get("name", ""),
                scopes=form.get("scopes", ""),
                expires_in_seconds=expires,
            )
        except ValueError as exc:
            logger.info("access token creation rejected: %s", exc)
            return _error(request, "token.invalid_name")
        tokens = await list_user_access_tokens_async(auth.user.id)
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse(
                {
                    "id": issued.token.id,
                    "name": issued.token.name,
                    "token": issued.raw_token,
                    "scopes": issued.token.scopes,
                    "expires_at": (
                        issued.token.expires_at.isoformat()
                        if issued.token.expires_at
                        else None
                    ),
                },
                status_code=201,
            )
        return await _page(
            request,
            _t(request, "Access tokens"),
            "tokens.html",
            auth,
            section="tokens",
            tokens=tokens,
            issued_token=issued.raw_token,
            issued_token_name=issued.token.name,
            issued_token_scopes=issued.token.scopes,
        )

    @app.post("/account/tokens/{token_id}/revoke")
    async def revoke_account_token(request: Request, token_id: int) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        if not is_elevated(auth.session):
            return _error(request, "auth.step_up_required")
        if not await revoke_access_token_async(token_id, user_id=auth.user.id):
            return _error(request, "token.unknown")
        return RedirectResponse("/account/tokens", status_code=303)

    @app.get("/me")
    async def me(request: Request) -> Response:
        auth = await _current(request)
        if auth is not None:
            info = await user_info_async(auth.user)
            return JSONResponse(
                {
                    "id": auth.user.id,
                    "user_id": auth.user.id,
                    "subject": str(auth.user.id),
                    "username": info.username if info is not None else None,
                    "email": info.email if info is not None else None,
                    "display_name": (info.display_name if info is not None else None),
                    "name": info.display_name if info is not None else None,
                    "expires_at": (
                        auth.session.expires_at.isoformat()
                        if auth.session.expires_at
                        else None
                    ),
                    "elevated": is_elevated(auth.session),
                }
            )
        token_auth = await _bearer(request)
        if token_auth is not None:
            info = await user_info_async(token_auth.user)
            return JSONResponse(
                {
                    "id": token_auth.user.id,
                    "user_id": token_auth.user.id,
                    "subject": str(token_auth.user.id),
                    "username": info.username if info is not None else None,
                    "email": info.email if info is not None else None,
                    "display_name": (info.display_name if info is not None else None),
                    "name": (info.display_name if info is not None else None),
                    "token": {
                        "id": token_auth.token.id,
                        "name": token_auth.token.name,
                        "scopes": token_auth.token.scopes,
                    },
                }
            )
        return JSONResponse(
            {"error": "unauthenticated", "code": "auth.session_invalid"},
            status_code=401,
        )

    @app.get("/api/me")
    async def api_me(request: Request) -> Response:
        return await me(request)

    # --- authentication routes ------------------------------------------------

    @app.get("/auth/login", response_class=HTMLResponse)
    async def login_page(request: Request, next: str = "/") -> Response:
        target = _safe_next(settings, next)
        auth = await _current(request)
        if auth is not None:
            return RedirectResponse(target, status_code=303)
        token = secrets.token_urlsafe(32)
        return _anonymous_page(
            request,
            _t(request, "Sign in"),
            "login.html",
            token=token,
            next=target,
            error=None,
        )

    @app.post("/auth/login", response_class=HTMLResponse)
    async def login_submit(request: Request) -> Response:
        form = await _form(request)
        target = _safe_next(settings, form.get("next", "/"))
        if not await _verify_csrf(request, form):
            return _error(request, "auth.csrf_invalid")
        identifier = (
            form.get("username") or form.get("email") or form.get("identifier") or ""
        ).strip()
        password = form.get("password", "")
        try:
            issued = await login_async(
                identifier,
                password,
                ttl_seconds=settings.session_ttl_seconds,
                max_failures=settings.login_max_failures,
                window_seconds=settings.login_window_seconds,
                lockout_seconds=settings.login_lockout_seconds,
                user_agent=request.headers.get("user-agent"),
            )
        except LoginThrottledError:
            return _error(request, "auth.throttled")
        except AccountDisabledError:
            return _error(request, "auth.user_disabled")
        except InvalidCredentialsError:
            return _error(request, "auth.invalid_credentials")
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(
            settings.session_cookie,
            issued.raw_token,
            max_age=settings.session_ttl_seconds,
            **_cookie_kwargs(),
        )
        response.set_cookie(
            settings.csrf_cookie,
            issued.csrf_token,
            max_age=settings.session_ttl_seconds,
            **_cookie_kwargs(),
        )
        return response

    @app.get("/auth/logout")
    async def logout_without_post(request: Request) -> Response:
        return _error(request, "http.post_required")

    @app.post("/auth/logout")
    async def logout(request: Request) -> Response:
        form = await _form(request)
        auth = await _current(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        raw = request.cookies.get(settings.session_cookie)
        if raw:
            await revoke_session_async(raw)
        response = RedirectResponse("/auth/signed-out", status_code=303)
        response.delete_cookie(
            settings.session_cookie,
            path="/",
            domain=settings.cookie_domain or None,
        )
        response.delete_cookie(
            settings.csrf_cookie,
            path="/",
            domain=settings.cookie_domain or None,
        )
        return response

    @app.get("/auth/signed-out", response_class=HTMLResponse)
    async def signed_out(request: Request) -> Response:
        token = secrets.token_urlsafe(32)
        return _anonymous_page(
            request,
            _t(request, "Signed out"),
            "signed_out.html",
            token=token,
        )

    @app.get("/auth/step-up", response_class=HTMLResponse)
    async def step_up_page(request: Request, next: str = "/") -> Response:
        auth = await _current(request)
        target = _safe_next(settings, next)
        if auth is None:
            return RedirectResponse(
                f"/auth/login?next={quote(target, safe='')}", status_code=303
            )
        return await _page(
            request,
            _t(request, "Confirm your password"),
            "step_up.html",
            auth,
            section="security",
            next=target,
        )

    @app.post("/auth/step-up")
    async def step_up_submit(request: Request) -> Response:
        auth = await _current(request)
        if auth is None:
            return _guard_failure(request)
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        password = form.get("password", "")
        ok = await elevate_session_async(
            auth.session,
            password,
            ttl_seconds=settings.step_up_ttl_seconds,
        )
        if not ok:
            return _error(request, "password.invalid")
        target = _safe_next(settings, form.get("next", "/"))
        return RedirectResponse(target, status_code=303)

    if policy.switcher():

        @app.get("/locale/{lang}")
        async def switch_locale(
            request: Request, lang: str, next: str = "/"
        ) -> Response:
            matched = policy.match(lang)
            if matched is None:
                return _error(request, "language.unsupported")
            locale = policy.catalog(matched)
            target = _safe_next(settings, next)
            response = RedirectResponse(target, status_code=303)
            response.set_cookie(
                LOCALE_COOKIE,
                locale_tag(locale),
                max_age=365 * 24 * 3600,
                **_cookie_kwargs(),
            )
            return response

    # --- administration routes ------------------------------------------------

    @app.get("/admin")
    async def admin_index() -> Response:
        return RedirectResponse("/admin/users", status_code=303)

    @app.get("/admin/users", response_class=HTMLResponse)
    async def admin_users(request: Request, q: str = "") -> Response:
        auth, denied = await _guard(request, "read", "user.users")
        if denied is not None:
            return denied
        rows = await list_users_async(limit=200)
        if q:
            needle = q.casefold()
            rows = [
                row
                for row in rows
                if needle in str(row["username"] or "").casefold()
                or needle in str(row["email"] or "").casefold()
            ]
        if request.headers.get("HX-Request") == "true":
            locale = _locale(request)
            return _templates_for(locale).TemplateResponse(
                request=request,
                name="_users_table.html",
                context={"rows": rows, "q": q, "locale": locale},
            )
        return await _page(
            request,
            _t(request, "Users"),
            "users.html",
            auth,
            section="users",
            can_admin=True,
            rows=rows,
            q=q,
        )

    @app.get("/admin/users/{user_id}", response_class=HTMLResponse)
    async def admin_user(request: Request, user_id: int) -> Response:
        auth, denied = await _guard(request, "read", "user.users")
        if denied is not None:
            return denied
        data = await get_user_async(user_id)
        if data is None:
            return _error(request, "user.not_found", user_id=user_id)
        roles = await list_user_roles_async(user_id)
        groups = await list_user_groups_async(user_id)
        identities = await list_user_identities_async(user_id)
        assignable = await list_roles_async(limit=200)
        can_write = await checker.can(auth.user, "write", "user.users")
        can_assign_roles = await checker.can(auth.user, "write", "user.roles")
        return await _page(
            request,
            _t(request, "User %(id)s", id=user_id),
            "user_detail.html",
            auth,
            section="users",
            can_admin=True,
            data=data,
            roles=roles,
            groups=groups,
            identities=identities,
            assignable=assignable,
            can_write=can_write,
            can_assign_roles=can_assign_roles,
        )

    @app.post("/admin/users/{user_id}/roles")
    async def admin_assign_role(request: Request, user_id: int) -> Response:
        auth, denied = await _guard(request, "write", "user.roles")
        if denied is not None:
            return denied
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            role_id = int(form.get("role_id", ""))
        except ValueError:
            return _error(request, "role.unknown")
        try:
            await assign_role_async(user_id, role_id)
        except (LookupError, ValueError) as exc:
            logger.info("role assignment rejected: %s", exc)
            return _error(request, "role.unknown")
        return RedirectResponse(f"/admin/users/{user_id}", status_code=303)

    @app.post("/admin/users/{user_id}/roles/{role_id}/revoke")
    async def admin_revoke_role(
        request: Request, user_id: int, role_id: int
    ) -> Response:
        auth, denied = await _guard(request, "write", "user.roles")
        if denied is not None:
            return denied
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            await revoke_role_async(user_id, role_id)
        except (LookupError, ValueError) as exc:
            logger.info("role revocation rejected: %s", exc)
            return _error(request, "role.unknown")
        return RedirectResponse(f"/admin/users/{user_id}", status_code=303)

    @app.post("/admin/users/{user_id}/profile")
    async def admin_update_profile(request: Request, user_id: int) -> Response:
        auth, denied = await _guard(request, "write", "user.users")
        if denied is not None:
            return denied
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            await update_user_profile_async(
                user_id,
                username=(form.get("username") or "").strip() or None,
                email=(form.get("email") or "").strip() or None,
                display_name=form.get("display_name", ""),
                status=form.get("status") or None,
            )
        except (LookupError, ValueError) as exc:
            logger.info("profile update rejected: %s", exc)
            return _error(request, "profile.invalid")
        return RedirectResponse(f"/admin/users/{user_id}", status_code=303)

    @app.post("/admin/users/{user_id}/status")
    async def admin_set_status(request: Request, user_id: int) -> Response:
        auth, denied = await _guard(request, "write", "user.users")
        if denied is not None:
            return denied
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        status = form.get("status") or ""
        try:
            await set_user_status_async(user_id, status)
        except (LookupError, ValueError) as exc:
            logger.info("status update rejected: %s", exc)
            return _error(request, "profile.invalid")
        return RedirectResponse(f"/admin/users/{user_id}", status_code=303)

    @app.get("/admin/groups", response_class=HTMLResponse)
    async def admin_groups(request: Request) -> Response:
        auth, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        rows = await list_groups_async(limit=200)
        can_write = await checker.can(auth.user, "write", "user.groups")
        return await _page(
            request,
            _t(request, "Groups"),
            "groups.html",
            auth,
            section="groups",
            can_admin=True,
            rows=rows,
            can_write=can_write,
        )

    @app.post("/admin/groups")
    async def admin_create_group(request: Request) -> Response:
        auth, denied = await _guard(request, "write", "user.groups")
        if denied is not None:
            return denied
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        parent = form.get("parent_id") or None
        try:
            await create_group_async(
                form.get("name", "").strip(),
                int(parent) if parent else None,
            )
        except (LookupError, ValueError) as exc:
            logger.info("group creation rejected: %s", exc)
            return _error(request, "group.invalid")
        return RedirectResponse("/admin/groups", status_code=303)

    @app.get("/admin/groups/{group_id}", response_class=HTMLResponse)
    async def admin_group(request: Request, group_id: int) -> Response:
        auth, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        members = await list_group_members_async(group_id)
        roles = await list_group_roles_async(group_id)
        manageable = await _can_manage_group(auth.user, group_id)
        users: list[dict[str, Any]] = []
        if manageable:
            users = await list_users_async(limit=500)
        return await _page(
            request,
            _t(request, "Group %(id)s", id=group_id),
            "group_detail.html",
            auth,
            section="groups",
            can_admin=True,
            group_id=group_id,
            members=members,
            roles=roles,
            manageable=manageable,
            users=users,
        )

    @app.post("/admin/groups/{group_id}/members")
    async def admin_add_member(request: Request, group_id: int) -> Response:
        auth, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        if not await _can_manage_group(auth.user, group_id):
            return _error(request, "group.forbidden")
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            user_id = int(form.get("user_id", ""))
            await add_group_member_async(user_id, group_id)
        except (LookupError, ValueError) as exc:
            logger.info("group membership rejected: %s", exc)
            return _error(request, "group.invalid")
        return RedirectResponse(f"/admin/groups/{group_id}", status_code=303)

    @app.post("/admin/groups/{group_id}/members/{user_id}/remove")
    async def admin_remove_member(
        request: Request, group_id: int, user_id: int
    ) -> Response:
        auth, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        if not await _can_manage_group(auth.user, group_id):
            return _error(request, "group.forbidden")
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        await remove_group_member_async(user_id, group_id)
        return RedirectResponse(f"/admin/groups/{group_id}", status_code=303)

    @app.post("/admin/groups/{group_id}/delete")
    async def admin_delete_group(request: Request, group_id: int) -> Response:
        auth, denied = await _guard(request, "write", "user.groups")
        if denied is not None:
            return denied
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            await delete_group_async(group_id)
        except (LookupError, ValueError) as exc:
            logger.info("group deletion rejected: %s", exc)
            return _error(request, "group.invalid")
        return RedirectResponse("/admin/groups", status_code=303)

    @app.get("/admin/roles", response_class=HTMLResponse)
    async def admin_roles(request: Request) -> Response:
        auth, denied = await _guard(request, "read", "user.roles")
        if denied is not None:
            return denied
        roles = await list_roles_async(limit=200)
        return await _page(
            request,
            _t(request, "Roles"),
            "roles.html",
            auth,
            section="roles",
            can_admin=True,
            roles=roles,
        )

    @app.post("/admin/roles/{role_id}/delete")
    async def admin_delete_role(request: Request, role_id: int) -> Response:
        auth, denied = await _guard(request, "write", "user.roles")
        if denied is not None:
            return denied
        form = await _form(request)
        if not await _verify_csrf(request, form, auth):
            return _error(request, "auth.csrf_invalid")
        try:
            await delete_role_async(role_id)
        except (LookupError, ValueError) as exc:
            logger.info("role deletion rejected: %s", exc)
            return _error(request, "role.unknown")
        return RedirectResponse("/admin/roles", status_code=303)

    @app.get("/admin/audits", response_class=HTMLResponse)
    async def admin_audits(request: Request) -> Response:
        auth, denied = await _guard(request, "read", "user.audits")
        if denied is not None:
            return denied
        audits = await list_permission_audits_async(limit=200)
        return await _page(
            request,
            _t(request, "Audits"),
            "audits.html",
            auth,
            section="audits",
            can_admin=True,
            audits=audits,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception) -> Response:
        logger.exception("unhandled error on %s", request.url.path)
        return _error(request, "common.internal_error")

    return app


def from_environment() -> FastAPI:
    """Zero-argument uvicorn factory reading ``USER_*`` variables."""
    from rhosocial.user.app.local.serve import settings_from_environment

    return create_web_app(settings_from_environment())


def run(host: str | None = None, port: int | None = None) -> None:
    """Run the local web app with a Windows-friendly event loop."""
    import uvicorn

    host = host or os.environ.get("USER_APP_HOST", "0.0.0.0")
    port = port or int(os.environ.get("USER_APP_PORT", "8000"))
    if sys.platform == "win32":
        import asyncio

        loop = asyncio.SelectorEventLoop()
        asyncio.set_event_loop(loop)
        config = uvicorn.Config(
            "rhosocial.user.app.local.web:from_environment",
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
        "rhosocial.user.app.local.web:from_environment",
        factory=True,
        host=host,
        port=port,
    )


if __name__ == "__main__":
    run()


__all__ = ["create_web_app", "from_environment", "run"]
