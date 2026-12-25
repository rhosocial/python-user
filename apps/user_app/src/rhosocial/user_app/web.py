# apps/user_app/src/rhosocial/user_app/web.py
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
import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping, Optional
from urllib.parse import quote, urlencode, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from rhosocial.agentplane.security.csrf.base import CsrfConfig, check
from rhosocial.webui import WebUIAssets

from rhosocial.user.identity import federation
from rhosocial.user.identity.models import AsyncUser
from rhosocial.user.identity.password import check_password_async, verify_secret
from rhosocial.user.identity.session import (
    AsyncLocalSessionVerifier,
    AsyncUserAccountSource,
    DISABLED_STATUS,
    LocalSessionCodec,
)
from .profile import (
    AsyncUserInfo,
    create_user_async,
    find_by_email_async,
    find_by_username_async,
    user_info_async,
)
from .management import (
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
from rhosocial.user.rbac.models import AsyncRole

from .app import build_application
from .bootstrap import configure_async_models
from .directory_sync import (
    TrackerSyncConfig,
    configure_tracker_sync,
)
from .keycloak_admin import (
    KeycloakAdminConfig,
    KeycloakAdminError,
    configure_keycloak_admin,
)
from .errors import DEFAULT_ERROR, ERROR_SPECS
from .i18n import (
    DEFAULT_LOCALE,
    Locales,
    LOCALE_COOKIE,
    locale_tag,
    text_direction,
    translations,
)
from .oidc import (
    KeycloakOidcClient,
    OidcConfig,
    OidcError,
    new_code_verifier,
    new_nonce,
    new_state,
)
from .preferences import ensure_preferences_async, update_preferences_async
from .contacts import (
    SOCIAL_PROVIDERS,
    ensure_contact_async,
    find_by_phone_async,
    get_contact_async,
    get_sensitive_async,
    list_social_accounts_async,
    mask_national_id,
    register_social_account_async,
)
from .serve import settings_from_environment
from .security_headers import SecurityHeaders
from .session import decode_flow, decode_session, encode_flow, encode_session
from .settings import Settings
from .presentation import format_datetime_value

FLOW_COOKIE_SUFFIX = "_flow"
FLOW_TTL_SECONDS = 600

#: A scrypt hash of a value that is nobody's password. An unknown username is
#: verified against it so a failed lookup costs the same wall time as a wrong
#: password; the stored username space is therefore not enumerable by timing.
UNKNOWN_USER_HASH = (
    "scrypt$16384$8$1$vTey5T2EeB4UYT8SKPbvrA=="
    "$L7oVHUDzPvtK+ISrDSXVp/KLQ//n2cby76i75+GERqc="
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"

logger = logging.getLogger(__name__)

#: One Jinja environment per locale: the i18n extension keeps the translation
#: functions in the environment, so sharing one environment across requests
#: would race when two clients ask for different languages.
_TEMPLATES: dict[str, Jinja2Templates] = {}


def _templates_for(locale: str) -> Jinja2Templates:
    template_set = _TEMPLATES.get(locale)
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
        _TEMPLATES[locale] = template_set
    return template_set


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


def _app_base(settings: Settings) -> str:
    """The application's public base URL, derived from the OIDC callback."""
    suffix = "/auth/callback"
    redirect = settings.oidc_redirect_uri
    return redirect[: -len(suffix)] if redirect.endswith(suffix) else ""


def _safe_next(settings: Settings, value: str) -> str:
    """Allow a local path or an absolute URL on a trusted host.

    The login callback and ``/auth/continue`` both accept a return target.
    Anything else falls back to the application root, so a crafted ``next``
    cannot turn the login endpoint into an open redirect.
    """
    candidate = (value or "").strip()
    if not candidate:
        return "/"
    if candidate.startswith("/") and not candidate.startswith("//"):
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
    base = _app_base(settings)
    if base:
        host = urlsplit(base).hostname
        if host:
            hosts.add(host.lower())
    return candidate if parsed.hostname.lower() in hosts else "/"


async def _begin_flow(
    settings: Settings,
    oidc: Any,
    target: str,
    *,
    acr_values: str | None = None,
    prompt: str | None = None,
    max_age: int | None = None,
    ui_locales: str | None = None,
) -> Response:
    """Start an authorization-code flow and remember it in the flow cookie."""
    state, nonce, verifier = new_state(), new_nonce(), new_code_verifier()
    url = await oidc.authorization_url(
        state=state,
        nonce=nonce,
        code_verifier=verifier,
        acr_values=acr_values,
        prompt=prompt,
        max_age=max_age,
        ui_locales=ui_locales,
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
            next=target,
        ),
        max_age=FLOW_TTL_SECONDS,
        httponly=True,
        secure=settings.session_secure,
        samesite="lax",
        path="/auth",
        domain=settings.cookie_domain or None,
    )
    return response


async def _refuse_if_disabled(user: Any) -> Any:
    info = await user_info_async(user)
    if info is not None and info.status == "disabled":
        raise LoginRefused(f"user {user.id} is disabled")
    return user


async def _grant_bootstrap_admin(
    settings: Settings, user: Any, claims: Mapping[str, Any]
) -> None:
    """Give the configured first administrator the identity_admin role.

    The grant is idempotent and runs after every successful login; an empty
    configuration changes nothing. This is the deployment's only automatic role
    assignment -- all other roles are explicit operator actions.
    """
    subject = str(claims.get("sub") or "")
    email = str(claims.get("email") or "")
    email_verified = (
        claims.get("email_verified") is True
        or str(claims.get("email_verified")).lower() == "true"
    )
    matches = bool(
        (settings.bootstrap_admin_sub and subject == settings.bootstrap_admin_sub)
        or (
            settings.bootstrap_admin_email
            and email_verified
            and email == settings.bootstrap_admin_email
        )
    )
    if not matches or user is None or user.id is None:
        return
    role = await AsyncRole.find_one(AsyncRole.c.name == "identity_admin")
    if role is None:
        logger.warning("bootstrap admin configured, but identity_admin role is missing")
        return
    await assign_role_async(user.id, role.id)
    logger.info("bootstrap admin granted identity_admin to user %s", user.id)


async def _generate_username(candidate: str, subject: str) -> str:
    """Return a username that is free, never an existing user's identity."""
    base = candidate.strip() or f"kc-{subject[:16]}"
    for attempt in range(5):
        suffix = (
            ""
            if attempt == 0
            else f"-{subject[:8]}" + (f"-{attempt}" if attempt > 1 else "")
        )
        name = f"{base}{suffix}"
        if await find_by_username_async(name) is None:
            return name
    raise ValueError("could not allocate a unique username")


def _email_is_verified(claims: Mapping[str, Any]) -> bool:
    value = claims.get("email_verified")
    return value is True or str(value).lower() == "true"


def _phone_is_verified(claims: Mapping[str, Any]) -> bool:
    value = claims.get("phone_number_verified")
    return value is True or str(value).lower() == "true"


async def _ensure_local_user(claims: Mapping[str, Any]) -> Any:
    """Resolve ``(keycloak, sub)`` to a local user, creating it on first sight.

    An existing account is reused only when the link is already recorded or
    when the provider asserts a verified email or phone. Unverified identifiers
    are never trusted: they would let whoever can set that claim take over an
    existing local account.
    """
    subject = str(claims.get("sub") or "")
    if not subject:
        raise ValueError("the ID token has no subject")
    existing = await federation.find_user_by_external_identity_async(
        federation.PROVIDER_KEYCLOAK, subject
    )
    if existing is not None:
        return await _refuse_if_disabled(existing)

    claimed_email = str(claims.get("email") or "")
    email_verified = bool(claimed_email) and _email_is_verified(claims)
    claimed_phone = str(claims.get("phone_number") or "")
    phone_verified = bool(claimed_phone) and _phone_is_verified(claims)

    user = None
    if email_verified:
        user = await find_by_email_async(claimed_email)
    if user is None and phone_verified:
        user = await find_by_phone_async(claimed_phone)

    username_source = str(
        claims.get("preferred_username") or claimed_email or f"kc-{subject[:16]}"
    )
    display_name = claims.get("name")
    email = claimed_email if email_verified else f"{subject}@keycloak.invalid"

    if user is None:
        username = await _generate_username(username_source, subject)
        try:
            user = await create_user_async(
                username,
                email,
                display_name=str(display_name) if display_name else None,
            )
        except Exception:
            # A concurrent first login may have won the unique username/email;
            # a verified email means it is the same account, otherwise retry
            # with a subject-suffixed name instead of adopting someone else's.
            if email_verified:
                recovered = await find_by_email_async(claimed_email)
                if recovered is not None:
                    user = recovered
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
    if phone_verified:
        contact = await get_contact_async(user)
        phone_owner = await find_by_phone_async(claimed_phone)
        if contact is None and (phone_owner is None or phone_owner.id == user.id):
            await ensure_contact_async(user, phone=claimed_phone, phone_verified=True)
        elif phone_owner is not None and phone_owner.id != user.id:
            logger.warning(
                "verified phone already belongs to user %s; not attaching it to %s",
                phone_owner.id,
                user.id,
            )
    return await _refuse_if_disabled(user)


def create_web_app(
    settings: Settings,
    *,
    oidc_client: Optional[KeycloakOidcClient] = None,
    configure_models: bool = True,
    user_sync: Optional[UserSync] = None,
) -> FastAPI:
    """Assemble the web app (login + dashboard + the REST shell)."""
    policy = Locales.policy(settings)
    configure_keycloak_admin(KeycloakAdminConfig.from_settings(settings))
    configure_tracker_sync(TrackerSyncConfig.from_settings(settings))
    application = build_application(settings)
    oidc = oidc_client if oidc_client is not None else _oidc_from_settings(settings)
    ensure_user: UserSync = user_sync or _ensure_local_user

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if configure_models:
            await configure_async_models(settings.connection)

        async def flush_sync_queue() -> None:
            from .directory_sync import flush_pending_async

            while True:
                try:
                    await flush_pending_async()
                except Exception:  # noqa: BLE001 - a retry loop must keep running
                    logger.exception("tracker directory retry flush failed")
                await asyncio.sleep(60)

        retry_task = None
        if settings.tracker_sync_url and settings.tracker_sync_token:
            retry_task = asyncio.create_task(flush_sync_queue())
        try:
            yield
        finally:
            if retry_task is not None:
                retry_task.cancel()
            if oidc is not None:
                await oidc.aclose()

    app = FastAPI(title="rhosocial-user", lifespan=lifespan)
    # The shared design system first: "/static" would otherwise swallow
    # "/static/webui" (Starlette matches mounts in registration order).
    app.mount(
        "/static/webui",
        StaticFiles(directory=str(WebUIAssets.static_directory())),
        name="webui",
    )
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # Report-only until the reports stay quiet; see security_headers.py.
    app.add_middleware(SecurityHeaders)

    @app.middleware("http")
    async def locale_middleware(request: Request, call_next):
        """Resolve the language before any page renders.

        Cookie first (an explicit choice), then the browser's list, then English.
        """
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

    # Probes are useful for a deployment and do not depend on a session.
    application.mount_rest(app)

    #: The standalone (local) sign-in is the configured mode when OIDC is not.
    local_login = settings.local_login
    local_verifier: Optional[AsyncLocalSessionVerifier] = None
    if local_login:
        local_verifier = AsyncLocalSessionVerifier(
            secret=settings.session_secret,
            accounts=AsyncUserAccountSource(status_model=AsyncUserInfo),
        )

    def _session(request: Request) -> Optional[dict[str, Any]]:
        if local_login:
            # Signature and expiry only here; the account row (status + epoch)
            # is re-read by the verifier in ``_current_user`` for every request.
            session = LocalSessionCodec.decode(
                request.cookies.get(settings.session_cookie, ""),
                settings.session_secret,
            )
            if session is None:
                return None
            return {
                "sub": session.subject,
                "iat": session.issued_at,
                "exp": session.expires_at,
                "session_epoch": session.session_epoch,
                "csrf": request.cookies.get(csrf.cookie_name, ""),
            }
        return decode_session(
            request.cookies.get(settings.session_cookie, ""), settings.session_secret
        )

    def _t(request: Request, message: str, **values: Any) -> str:
        text = request.state.translations.gettext(message)
        return text % values if values else text

    def _error(
        request: Request,
        code: str,
        *,
        status: int | None = None,
        **params: Any,
    ) -> HTMLResponse:
        locale = getattr(request.state, "locale", DEFAULT_LOCALE)
        spec = ERROR_SPECS.get(code, ERROR_SPECS[DEFAULT_ERROR])
        if code == DEFAULT_ERROR or code not in ERROR_SPECS:
            params.setdefault("request_id", uuid.uuid4().hex[:8])
        gettext = translations(locale).gettext
        message = gettext(spec.message)
        if params:
            message = message % params
        return _templates_for(locale).TemplateResponse(
            request=request,
            name="error.html",
            context={
                "title": gettext(spec.title),
                "message": message,
                "error_code": code,
                "actor": None,
                "section": "",
                "locale": locale,
            },
            status_code=status or spec.status,
        )

    csrf = CsrfConfig(cookie_name=settings.csrf_cookie, secure=settings.session_secure)
    # Revocation must be visible on the next request: do not let an
    # in-process decision cache outlive a role/status change.
    checker = AsyncPermissionChecker(ttl_seconds=0)

    async def _current_user(request: Request) -> Any:
        if local_login:
            if local_verifier is None:
                return None
            session = await local_verifier.verify(
                request.cookies.get(settings.session_cookie, "")
            )
            if session is None:
                return None
            return await AsyncUser.find_one(session.user_id)
        payload = _session(request)
        if payload is None:
            return None
        user = await federation.find_user_by_external_identity_async(
            federation.PROVIDER_KEYCLOAK, str(payload["sub"])
        )
        if user is None:
            return None
        try:
            return await _refuse_if_disabled(user)
        except LoginRefused:
            return None

    async def _guard(request: Request, action: str, resource: str):
        user = await _current_user(request)
        if user is None:
            return None, RedirectResponse("/auth/login", status_code=303)
        if not await checker.can(user, action, resource):
            return None, _error(
                request, "permission.missing", resource=resource, action=action
            )
        return user, None

    def _page(
        request: Request,
        title: str,
        template: str,
        actor: Any,
        *,
        section: str = "",
        **context: Any,
    ) -> HTMLResponse:
        payload = _session(request)
        locale = getattr(request.state, "locale", DEFAULT_LOCALE)
        context.update(
            title=title,
            actor=actor,
            section=section,
            account=payload,
            locale=locale,
        )
        csrf_token = ""
        if actor is not None and payload is not None:
            csrf_token = str(payload.get("csrf") or "")
            if csrf_token:
                context["token"] = csrf_token
                context["csrf_field"] = csrf.form_field
        response = _templates_for(locale).TemplateResponse(
            request=request, name=template, context=context
        )
        if csrf_token:
            # The token must be readable by the sibling surfaces of the same
            # site, so it travels exactly like the session cookie: the same
            # Domain= when one is configured, host-only otherwise.
            # ``cookie_header`` cannot express Domain=, so it is set here.
            response.set_cookie(
                csrf.cookie_name,
                csrf_token,
                path="/",
                secure=csrf.secure,
                samesite=csrf.same_site,
                domain=settings.cookie_domain or None,
            )
        return response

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
        if user is None:
            return RedirectResponse("/auth/login", status_code=303)
        preferences = None
        identities = []
        contact = None
        sensitive = None
        social_accounts = []
        if user is not None:
            preferences = await ensure_preferences_async(user)
            identities = await list_user_identities_async(user.id)
            contact = await get_contact_async(user)
            sensitive = await get_sensitive_async(user)
            social_accounts = await list_social_accounts_async(user)
        expires_at = None
        exp = payload.get("exp")
        if isinstance(exp, (int, float)):
            expires_at = datetime.fromtimestamp(int(exp), tz=timezone.utc)
        return _page(
            request,
            _t(request, "Overview"),
            "dashboard.html",
            user,
            section="home",
            expires_at=expires_at,
            preferences=preferences,
            identities=identities,
            contact=contact,
            sensitive=sensitive,
            social_accounts=social_accounts,
            masked_national_id=mask_national_id(
                sensitive.national_id if sensitive else None
            ),
            social_providers=SOCIAL_PROVIDERS,
        )

    @app.post("/account/preferences")
    async def save_preferences(request: Request) -> Response:
        payload = _session(request)
        if payload is None:
            return RedirectResponse("/auth/login", status_code=303)
        user = await _current_user(request)
        if user is None:
            return RedirectResponse("/auth/login", status_code=303)
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _error(request, "auth.csrf_invalid")
        try:
            preferences = await update_preferences_async(
                user,
                locale=form.get("locale") or None,
                timezone=form.get("timezone") or None,
                currency=form.get("currency") or None,
            )
        except ValueError as exc:
            logger.info("preference update rejected: %s", exc)
            return _error(request, "preference.invalid")
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            LOCALE_COOKIE,
            locale_tag(preferences.locale),
            max_age=365 * 24 * 3600,
            httponly=True,
            secure=settings.session_secure,
            samesite="lax",
            path="/",
            domain=settings.cookie_domain or None,
        )
        return response

    @app.post("/account/social")
    async def save_social_account(request: Request) -> Response:
        payload = _session(request)
        if payload is None:
            return RedirectResponse("/auth/login", status_code=303)
        user = await _current_user(request)
        if user is None:
            return RedirectResponse("/auth/login", status_code=303)
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _error(request, "auth.csrf_invalid")
        try:
            await register_social_account_async(
                user,
                form.get("provider", ""),
                form.get("handle", ""),
                display_name=form.get("display_name") or None,
            )
        except ValueError as exc:
            logger.info("social account registration rejected: %s", exc)
            return _error(request, "social.invalid")
        return RedirectResponse("/", status_code=303)

    @app.get("/me")
    async def me(request: Request) -> Response:
        payload = _session(request)
        if payload is None:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        if await _current_user(request) is None:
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
    async def admin_users(request: Request, q: str = "") -> Response:
        actor, denied = await _guard(request, "read", "user.users")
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
            locale = getattr(request.state, "locale", DEFAULT_LOCALE)
            return _templates_for(locale).TemplateResponse(
                request=request,
                name="_users_table.html",
                context={"rows": rows, "q": q, "locale": locale},
            )
        return _page(
            request,
            _t(request, "Users"),
            "users.html",
            actor,
            section="users",
            rows=rows,
            q=q,
        )

    @app.get("/admin/users/{user_id}", response_class=HTMLResponse)
    async def admin_user(request: Request, user_id: int) -> Response:
        actor, denied = await _guard(request, "read", "user.users")
        if denied is not None:
            return denied
        data = await get_user_async(user_id)
        if data is None:
            return _error(request, "user.not_found", user_id=user_id)
        roles = await list_user_roles_async(user_id)
        groups = await list_user_groups_async(user_id)
        identities = await list_user_identities_async(user_id)
        assignable = await list_roles_async(limit=200)
        can_write = await checker.can(actor, "write", "user.users")
        can_assign_roles = await checker.can(actor, "write", "user.roles")
        return _page(
            request,
            _t(request, "User %(id)s", id=user_id),
            "user_detail.html",
            actor,
            section="users",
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
            return _error(request, "auth.csrf_invalid")
        try:
            role_id = int(form.get("role_id", ""))
        except ValueError:
            return _error(request, "role.unknown")
        try:
            await assign_role_async(user_id, role_id)
        except LookupError as exc:
            logger.info("role assignment rejected: %s", exc)
            return _error(request, "role.unknown")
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
            return _error(request, "auth.csrf_invalid")
        try:
            await update_user_profile_async(
                user_id,
                username=form.get("username") or None,
                email=form.get("email") or None,
                display_name=form.get("display_name", ""),
                status=form.get("status") or None,
            )
        except (LookupError, ValueError) as exc:
            logger.info("profile update rejected: %s", exc)
            return _error(request, "profile.invalid")
        except KeycloakAdminError as exc:
            logger.warning("Keycloak admin update failed: %s", exc)
            return _error(request, "keycloak.admin_unavailable", status=503)
        return RedirectResponse(f"/admin/users/{user_id}", status_code=303)

    @app.get("/admin/groups", response_class=HTMLResponse)
    async def admin_groups(request: Request) -> Response:
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        rows = await list_groups_async(limit=200)
        can_write = await checker.can(actor, "write", "user.groups")
        return _page(
            request,
            _t(request, "Groups"),
            "groups.html",
            actor,
            section="groups",
            rows=rows,
            can_write=can_write,
        )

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
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        members = await list_group_members_async(group_id)
        roles = await list_group_roles_async(group_id)
        manageable = await _can_manage_group(actor, group_id)
        users: list[dict[str, Any]] = []
        if manageable:
            users = await list_users_async(limit=500)
        return _page(
            request,
            _t(request, "Group %(id)s", id=group_id),
            "group_detail.html",
            actor,
            section="groups",
            group_id=group_id,
            members=members,
            roles=roles,
            manageable=manageable,
            users=users,
        )

    @app.post("/admin/groups/{group_id}/members")
    async def admin_add_member(request: Request, group_id: int) -> Response:
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        if not await _can_manage_group(actor, group_id):
            return _error(request, "group.forbidden")
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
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
        actor, denied = await _guard(request, "read", "user.groups")
        if denied is not None:
            return denied
        if not await _can_manage_group(actor, group_id):
            return _error(request, "group.forbidden")
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _error(request, "auth.csrf_invalid")
        await remove_group_member_async(user_id, group_id)
        return RedirectResponse(f"/admin/groups/{group_id}", status_code=303)

    @app.get("/admin/roles", response_class=HTMLResponse)
    async def admin_roles(request: Request) -> Response:
        actor, denied = await _guard(request, "read", "user.roles")
        if denied is not None:
            return denied
        roles = await list_roles_async(limit=200)
        return _page(
            request,
            _t(request, "Roles"),
            "roles.html",
            actor,
            section="roles",
            roles=roles,
        )

    @app.get("/admin/audits", response_class=HTMLResponse)
    async def admin_audits(request: Request) -> Response:
        actor, denied = await _guard(request, "read", "user.audits")
        if denied is not None:
            return denied
        audits = await list_permission_audits_async(limit=200)
        return _page(
            request,
            _t(request, "Audits"),
            "audits.html",
            actor,
            section="audits",
            audits=audits,
        )

    def _login_page(
        request: Request,
        *,
        token: str,
        next_path: str,
        error_code: str = "",
    ) -> Response:
        """Render the standalone sign-in form (and its last refusal, if any)."""
        locale = getattr(request.state, "locale", DEFAULT_LOCALE)
        gettext = translations(locale).gettext
        context: dict[str, Any] = {
            "title": gettext("Sign in"),
            "actor": None,
            "section": "",
            "account": None,
            "locale": locale,
            "token": token,
            "csrf_field": csrf.form_field,
            "next_path": next_path,
        }
        status = 200
        if error_code:
            spec = ERROR_SPECS.get(error_code, ERROR_SPECS[DEFAULT_ERROR])
            context["message"] = gettext(spec.message)
            context["error_code"] = error_code
            status = spec.status
        response = _templates_for(locale).TemplateResponse(
            request=request,
            name="login.html",
            context=context,
            status_code=status,
        )
        response.set_cookie(
            csrf.cookie_name,
            token,
            path="/",
            secure=csrf.secure,
            samesite=csrf.same_site,
            domain=settings.cookie_domain or None,
        )
        return response

    @app.get("/auth/login")
    async def login(request: Request, next: str = "/") -> Response:
        target = _safe_next(settings, next)
        if local_login:
            if not settings.session_secret:
                return _error(request, "auth.local_login_not_configured")
            # A valid cookie needs no second sign-in; the verifier re-reads
            # the account row, so a revoked session still lands on the form.
            if local_verifier is not None:
                session = await local_verifier.verify(
                    request.cookies.get(settings.session_cookie, "")
                )
                if session is not None:
                    return RedirectResponse(target, status_code=303)
            return _login_page(
                request, token=csrf.issue(), next_path=target
            )
        if oidc is None:
            return _error(request, "auth.oidc_not_configured")
        return await _begin_flow(
            settings,
            oidc,
            target,
            ui_locales=policy.canonical(request.state.locale),
        )

    @app.post("/auth/login")
    async def login_submit(request: Request) -> Response:
        """Verify a username and password and issue the signed cookie.

        A successful sign-in rotates the CSRF token and reissues it, so a
        token minted for the anonymous visit cannot be replayed against the
        signed-in session.
        """
        if not local_login:
            return _error(request, "auth.local_login_disabled")
        form = {key: str(value) for key, value in (await request.form()).items()}
        token = request.cookies.get(csrf.cookie_name, "")
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _error(request, "auth.csrf_invalid")
        if not settings.session_secret:
            return _error(request, "auth.local_login_not_configured")
        target = _safe_next(settings, form.get("next", "/"))
        username = form.get("username", "").strip()
        password = form.get("password", "")
        user = await find_by_username_async(username) if username else None
        if user is None:
            # Same cost as a wrong password: the username space is not
            # enumerable by how long a refusal takes.
            verify_secret(password, UNKNOWN_USER_HASH)
            return _login_page(
                request,
                token=token,
                next_path=target,
                error_code="auth.invalid_credentials",
            )
        if not await check_password_async(user, password):
            return _login_page(
                request,
                token=token,
                next_path=target,
                error_code="auth.invalid_credentials",
            )
        info = await user_info_async(user)
        if info is not None and info.status == DISABLED_STATUS:
            return _login_page(
                request,
                token=token,
                next_path=target,
                error_code="auth.user_disabled",
            )
        epoch = int(getattr(user, "session_epoch", 0) or 0)
        response = RedirectResponse(target, status_code=303)
        # Host-only, HttpOnly, SameSite=Lax, Path=/ and Secure per configuration.
        response.set_cookie(
            settings.session_cookie,
            LocalSessionCodec.encode(
                subject=str(user.id),
                session_epoch=epoch,
                secret=settings.session_secret,
                ttl_seconds=settings.session_ttl_seconds,
            ),
            max_age=settings.session_ttl_seconds,
            httponly=True,
            secure=settings.session_secure,
            samesite="lax",
            path="/",
        )
        response.set_cookie(
            csrf.cookie_name,
            csrf.issue(),
            path="/",
            secure=csrf.secure,
            samesite=csrf.same_site,
            domain=settings.cookie_domain or None,
        )
        return response

    @app.get("/auth/step-up")
    async def step_up(request: Request, next: str = "/") -> Response:
        """Re-authenticate for a sensitive operation, then return to *next*.

        ``prompt=login`` and ``max_age=0`` force the issuer to authenticate the
        person again instead of reusing its session; ``USER_STEP_UP_ACR`` names
        the authentication context (an MFA level, for example). The resource
        server decides whether the resulting token carries enough evidence.
        """
        if oidc is None:
            return _error(request, "auth.oidc_not_configured")
        if _session(request) is None:
            return RedirectResponse(
                f"/auth/login?next={quote(_safe_next(settings, next), safe='')}",
                status_code=303,
            )
        return await _begin_flow(
            settings,
            oidc,
            _safe_next(settings, next),
            acr_values=settings.step_up_acr or None,
            prompt="login",
            max_age=0,
            ui_locales=policy.canonical(request.state.locale),
        )

    @app.get("/auth/callback")
    async def callback(
        request: Request,
        code: Optional[str] = None,
        state: Optional[str] = None,
        error: Optional[str] = None,
    ) -> Response:
        if error:
            logger.info("the provider refused the login: %s", error)
            return _error(request, "auth.provider_refused")
        if not code or not state:
            return _error(request, "auth.callback_incomplete")
        flow = decode_flow(
            request.cookies.get(settings.session_cookie + FLOW_COOKIE_SUFFIX, ""),
            settings.session_secret,
        )
        if flow is None or flow.get("state") != state:
            return _error(request, "auth.state_invalid")
        if oidc is None:
            return _error(request, "auth.oidc_not_configured")
        try:
            result = await oidc.exchange(code=code, code_verifier=str(flow["verifier"]))
        except OidcError as exc:
            logger.warning("OIDC exchange failed: %s", exc)
            return _error(request, "auth.provider_error")
        if result.claims.get("nonce") != flow.get("nonce"):
            return _error(request, "auth.nonce_mismatch")

        try:
            user = await ensure_user(result.claims)
            await _grant_bootstrap_admin(settings, user, result.claims)
        except LoginRefused as exc:
            logger.info("login refused: %s", exc)
            return _error(request, "auth.user_disabled")
        except Exception:  # noqa: BLE001 - a failed JIT must not 500
            logger.exception("first-login user sync failed")
            return _error(request, "common.internal_error")

        now = int(time.time())
        access_exp = now + (result.expires_in or 300)
        target = _safe_next(settings, str(flow.get("next") or "/"))
        response = RedirectResponse(target, status_code=303)
        response.delete_cookie(
            settings.session_cookie + FLOW_COOKIE_SUFFIX,
            path="/auth",
            domain=settings.cookie_domain or None,
        )
        response.set_cookie(
            settings.session_cookie,
            encode_session(
                subject=result.subject,
                secret=settings.session_secret,
                ttl_seconds=settings.session_ttl_seconds,
                name=str(result.claims.get("name") or ""),
                email=str(result.claims.get("email") or ""),
                refresh_token=result.refresh_token,
                access_exp=access_exp,
            ),
            max_age=settings.session_ttl_seconds,
            httponly=True,
            secure=settings.session_secure,
            samesite="lax",
            path="/",
            domain=settings.cookie_domain or None,
        )
        if result.access_token:
            max_age = max(0, access_exp - now)
            response.set_cookie(
                settings.access_cookie,
                result.access_token,
                max_age=max_age,
                httponly=True,
                secure=settings.session_secure,
                samesite="lax",
                path="/",
                domain=settings.cookie_domain or None,
            )
        return response

    if policy.switcher():

        @app.get("/locale/{lang}")
        async def switch_locale(
            request: Request, lang: str, next: str = "/"
        ) -> Response:
            """Remember an explicit language choice for this browser."""
            matched = policy.match(lang)
            if matched is None:
                return _error(request, "language.unsupported")
            locale = policy.catalog(matched)
            target = next if next.startswith("/") and not next.startswith("//") else "/"
            response = RedirectResponse(target, status_code=303)
            response.set_cookie(
                LOCALE_COOKIE,
                locale_tag(locale),
                max_age=365 * 24 * 3600,
                httponly=True,
                secure=settings.session_secure,
                samesite="lax",
                path="/",
                domain=settings.cookie_domain or None,
            )
            return response

    @app.get("/auth/continue")
    async def continue_session(request: Request, next: str = "/") -> Response:
        """Refresh the access token and return to *next*, or start login."""
        target = _safe_next(settings, next)
        login_url = f"/auth/login?next={quote(target, safe='')}"
        payload = _session(request)
        if payload is None:
            return RedirectResponse(login_url, status_code=303)
        if await _current_user(request) is None:
            return RedirectResponse(login_url, status_code=303)
        now = int(time.time())
        remaining = int(payload.get("exp") or 0) - now
        if remaining <= 0:
            return RedirectResponse(login_url, status_code=303)
        access = request.cookies.get(settings.access_cookie, "")
        access_exp = int(payload.get("access_exp") or 0)
        if access and access_exp > now + 30:
            return RedirectResponse(target, status_code=303)
        refresh_token = str(payload.get("refresh_token") or "")
        if not refresh_token or oidc is None:
            return RedirectResponse(login_url, status_code=303)
        try:
            tokens = await oidc.refresh(refresh_token)
        except OidcError as exc:
            logger.info("access token refresh failed: %s", exc)
            return RedirectResponse(login_url, status_code=303)
        if tokens.subject and tokens.subject != str(payload.get("sub") or ""):
            logger.warning("refresh returned a different subject; refusing it")
            return RedirectResponse(login_url, status_code=303)
        new_access_exp = now + (tokens.expires_in or 300)
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(
            settings.session_cookie,
            encode_session(
                subject=str(payload["sub"]),
                secret=settings.session_secret,
                ttl_seconds=max(1, remaining),
                name=str(payload.get("name") or ""),
                email=str(payload.get("email") or ""),
                csrf=str(payload.get("csrf") or ""),
                refresh_token=tokens.refresh_token or refresh_token,
                access_exp=new_access_exp,
            ),
            max_age=max(1, remaining),
            httponly=True,
            secure=settings.session_secure,
            samesite="lax",
            path="/",
            domain=settings.cookie_domain or None,
        )
        response.set_cookie(
            settings.access_cookie,
            tokens.access_token,
            max_age=max(0, new_access_exp - now),
            httponly=True,
            secure=settings.session_secure,
            samesite="lax",
            path="/",
            domain=settings.cookie_domain or None,
        )
        return response

    @app.get("/auth/signed-out", response_class=HTMLResponse)
    async def signed_out(request: Request) -> Response:
        locale = getattr(request.state, "locale", DEFAULT_LOCALE)
        return _templates_for(locale).TemplateResponse(
            request=request,
            name="signed_out.html",
            context={
                "title": _t(request, "Signed out"),
                "actor": None,
                "section": "",
                "locale": locale,
            },
        )

    @app.get("/auth/logout")
    async def logout_without_post(request: Request) -> Response:
        return _error(request, "http.post_required")

    @app.post("/auth/logout")
    async def logout(request: Request) -> Response:
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not check(
            csrf,
            method=request.method,
            cookie=request.cookies.get(csrf.cookie_name),
            form=form,
        ):
            return _error(request, "auth.csrf_invalid")
        target = "/auth/signed-out"
        if oidc is not None:
            try:
                endpoint = await oidc.end_session_url()
            except OidcError:
                endpoint = ""
            base = _app_base(settings)
            if endpoint and base:
                params = {"post_logout_redirect_uri": f"{base}/auth/signed-out"}
                if settings.oidc_client_id:
                    params["client_id"] = settings.oidc_client_id
                target = f"{endpoint}?" + urlencode(params)
        response = RedirectResponse(target, status_code=303)
        response.delete_cookie(
            settings.session_cookie, path="/", domain=settings.cookie_domain or None
        )
        response.delete_cookie(
            settings.access_cookie, path="/", domain=settings.cookie_domain or None
        )
        return response

    return app


def from_environment() -> FastAPI:
    """Zero-argument factory for uvicorn: settings come from ``<BRAND>_USER_*``."""
    return create_web_app(settings_from_environment())


def run(host: str | None = None, port: int | None = None) -> None:
    """Run the app on a loop psycopg accepts (Windows needs SelectorEventLoop)."""
    import uvicorn

    from .settings import EnvironmentNames

    names = EnvironmentNames.from_environment()
    host = host or names.read("APP_HOST", "0.0.0.0")
    port = port or int(names.read("APP_PORT", "8000"))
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
