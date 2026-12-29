# src/rhosocial/user/identity/web/surface.py
"""A mountable, standalone login surface for any FastAPI application.

Why this is a router and not a set of routes: the same sign-in must appear in
the identity application, in the tracker, in the schedule and contact services,
and in whatever else needs a human to sign in.  Each of them serves it on its
own origin — one process, one host-only cookie, no shared container and no
parent-domain cookie.  Duplicating the form per application is how its
behaviour (CSRF, refusal codes, cookie attributes) drifts.

What the surface owns
    ``GET  /auth/login``   the form (or a redirect when a session is already valid)
    ``POST /auth/login``   the credential check and the signed cookie
    ``POST /auth/logout``  the CSRF-protected sign-out

What the host owns
    every cookie name and flag, the CSRF cookie, the session secret, the Jinja
    environment (and therefore the base shell the page extends), the username
    lookup, the password check and the account-state source.  Nothing above is
    defaulted here: they are deployment values, and the host's settings module
    is the one place that reads them from the environment.

Dependencies: ``fastapi``, ``jinja2`` and (for non-English catalogues) ``babel``
are imported only inside the code paths that need them, so this module is
importable without the ``[web]`` extra installed.  The session codec, the CSRF
value object and the catalogue are standard library only.
"""

from __future__ import annotations

from typing import Any, Iterable, Optional

from ..session import (
    ACTIVE_STATUS,
    AsyncLocalSessionVerifier,
    AsyncSessionAccountSource,
    LocalSessionCodec,
)
from .catalogue import LocalLoginCatalogue, LocalLoginTexts
from .cookies import LocalLoginCookie
from .csrf import LocalLoginCsrf
from .errors import (
    CSRF_INVALID,
    INVALID_CREDENTIALS,
    STATUS,
    USER_DISABLED,
)
from .locale import LocalLoginLocale
from .seams import (
    LocalProfileUsernameLookup,
    PasswordCheck,
    UsernameLookup,
)
from .templates import LocalLoginTemplates, TEMPLATE_NAME


class LocalLoginSurface:
    """The standalone sign-in form, its submission and its sign-out.

    :param usernames: resolves the typed username to the account row.  Defaults
                      to :class:`~.seams.LocalProfileUsernameLookup`, which
                      resolves ``user_infos.username`` to its ``users`` row; a
                      host with its own directory table passes its own seam.
    :param passwords: checks the password, and spends the same time when the
                      username is unknown.
    :param accounts:  re-reads the account state before a cookie is issued;
                      a disabled or deleted account is refused here.
    :param secret:    the HMAC secret of the signed session cookie.  The codec
                      itself is the shared :class:`~...session.LocalSessionCodec`
                      (the same one the session verifier reads), so the deployed
                      secret is the only thing a host supplies here.
    :param cookie:    the session cookie's name, flags and lifetime.
    :param csrf:      the double-submit cookie/field configuration.
    :param templates: the host's Jinja environment(s); see
                      :class:`~.templates.LocalLoginTemplates`.
    :param base_template: the host template this page extends, e.g. ``base.html``.
    :param login_path: where the form and its submission live (default
                      ``/auth/login``).
    :param logout_path: where the sign-out lives (default ``/auth/logout``).
    :param logout_redirect: where a completed sign-out sends the browser.
    :param extra_to_clear: additional cookie names cleared on sign-out (a host
                      that keeps a second session cookie names it here).
    :param locale:    which catalogue to render and which cookie remembers the
                      reader's choice.
    :param catalogue: the shipped login strings; injected when a deployment
                      ships its own translations of the same msgids.
    """

    def __init__(
        self,
        *,
        usernames: Optional[UsernameLookup] = None,
        passwords: PasswordCheck,
        accounts: AsyncSessionAccountSource,
        secret: str,
        cookie: LocalLoginCookie,
        csrf: LocalLoginCsrf,
        templates: Any,
        base_template: str,
        locale: LocalLoginLocale,
        login_path: str = "/auth/login",
        logout_path: str = "/auth/logout",
        logout_redirect: str = "/",
        extra_to_clear: Iterable[str] = (),
        catalogue: Optional[LocalLoginCatalogue] = None,
    ) -> None:
        if not secret:
            raise ValueError("the login surface needs a session secret")
        if not base_template:
            raise ValueError("the login surface needs the host's base template name")
        self._usernames = usernames or LocalProfileUsernameLookup()
        self._passwords = passwords
        self._accounts = accounts
        self._secret = secret
        self._cookie = cookie
        self._csrf = csrf
        self._locale = locale
        self._templates = LocalLoginTemplates(templates)
        self._base_template = base_template
        self._login_path = login_path
        self._logout_path = logout_path
        self._logout_redirect = logout_redirect
        self._extra_to_clear = tuple(extra_to_clear)
        self._catalogue = catalogue or LocalLoginCatalogue()
        self._verifier = AsyncLocalSessionVerifier(secret, accounts)
        self._router = self._build_router()

    @property
    def router(self) -> Any:
        """The ``APIRouter`` the host mounts with ``include_router``."""
        return self._router

    @property
    def verifier(self) -> AsyncLocalSessionVerifier:
        """The cookie verifier the login routes use.

        A host that guards its own pages with the same signed cookie uses this
        instance, so the two checks cannot drift (same secret, same account
        source, same epoch rule).
        """
        return self._verifier

    @property
    def login_path(self) -> str:
        return self._login_path

    @property
    def logout_path(self) -> str:
        return self._logout_path

    def mount_assets(self, app: Any, path: str = "/static/webui") -> None:
        """Serve the shared design system's stylesheets from this process.

        The page uses the shared classes (``card``, ``field``, ``button``) and
        the host's base shell links ``tokens.css`` / ``base.css`` from that
        mount.  A host that already serves them at the same path is left alone;
        a host without them gets the files locally, so the page renders on an
        isolated network.  ``rhosocial.webui`` is imported here, not at module
        scope, because a deployment may serve the styles itself.
        """
        from fastapi.staticfiles import StaticFiles
        from rhosocial.webui import WebUIAssets

        if any(getattr(route, "path", "") == path for route in app.routes):
            return
        app.mount(path, StaticFiles(directory=str(WebUIAssets.static_directory())), name="webui")

    # -- routing ---------------------------------------------------------

    def _build_router(self) -> Any:
        from fastapi import APIRouter, Request

        router = APIRouter()

        async def login_form(request):
            return await self._form(request)

        async def login_submit(request):
            return await self._submit(request)

        async def logout(request):
            return await self._logout(request)

        # FastAPI reads the *runtime* annotation to recognise the request
        # object; ``from __future__ import annotations`` would leave it a
        # string, and importing FastAPI at module scope would make the web
        # extra mandatory.  The annotations are therefore set here, on the
        # functions FastAPI will actually inspect.
        for handler in (login_form, login_submit, logout):
            handler.__annotations__ = {"request": Request}

        router.add_api_route(
            self._login_path, login_form, methods=["GET"], name="local_login_form"
        )
        router.add_api_route(
            self._login_path, login_submit, methods=["POST"], name="local_login_submit"
        )
        router.add_api_route(self._logout_path, logout, methods=["POST"], name="local_logout")
        return router

    async def _form(self, request: Any) -> Any:
        """Render the form, or skip it when the cookie is still valid."""
        from fastapi.responses import RedirectResponse

        target = self._target(request.query_params.get("next"))
        session = await self._verifier.verify(request.cookies.get(self._cookie.name, ""))
        if session is not None:
            return RedirectResponse(target, status_code=303)
        return self._page(request, next_path=target, token=self._csrf.issue())

    async def _submit(self, request: Any) -> Any:
        """Verify a username and password, then sign the session cookie."""
        from fastapi.responses import RedirectResponse

        form = {key: str(value) for key, value in (await request.form()).items()}
        cookie = request.cookies.get(self._csrf.cookie_name)
        target = self._target(form.get("next"))
        if not self._csrf.check(
            method=request.method,
            cookie=cookie,
            header=request.headers.get(self._csrf.header_name),
            form=form,
        ):
            return self._page(
                request,
                next_path=target,
                token=cookie or self._csrf.issue(),
                error_code=CSRF_INVALID,
            )
        username = form.get("username", "").strip()
        password = form.get("password", "")
        user = await self._usernames.find_user(username) if username else None
        if user is None:
            # Same cost as a wrong password: the username space is not
            # enumerable by how long a refusal takes.
            await self._passwords.refuse(password)
            return self._page(
                request,
                next_path=target,
                token=cookie or self._csrf.issue(),
                error_code=INVALID_CREDENTIALS,
            )
        if not await self._passwords.check(user, password):
            return self._page(
                request,
                next_path=target,
                token=cookie or self._csrf.issue(),
                error_code=INVALID_CREDENTIALS,
            )
        state = await self._accounts.load(str(user.id))
        if state is None or state.status != ACTIVE_STATUS:
            return self._page(
                request,
                next_path=target,
                token=cookie or self._csrf.issue(),
                error_code=USER_DISABLED,
            )
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(
            self._cookie.name,
            LocalSessionCodec.encode(
                subject=str(user.id),
                session_epoch=state.session_epoch,
                secret=self._secret,
                ttl_seconds=self._cookie.max_age,
            ),
            max_age=self._cookie.max_age,
            httponly=True,
            secure=self._cookie.secure,
            samesite=self._cookie.wire_samesite,
            path=self._cookie.path,
            domain=self._cookie.wire_domain,
        )
        # A successful sign-in rotates the token, so the one minted for the
        # anonymous visit cannot be replayed against the signed-in session.
        self._set_csrf_cookie(response, self._csrf.issue())
        return response

    async def _logout(self, request: Any) -> Any:
        """Clear the session cookies after the double-submit check."""
        from fastapi.responses import RedirectResponse

        form = {key: str(value) for key, value in (await request.form()).items()}
        cookie = request.cookies.get(self._csrf.cookie_name)
        if not self._csrf.check(
            method=request.method,
            cookie=cookie,
            header=request.headers.get(self._csrf.header_name),
            form=form,
        ):
            return self._page(
                request,
                next_path="/",
                token=cookie or self._csrf.issue(),
                error_code=CSRF_INVALID,
            )
        response = RedirectResponse(self._logout_redirect, status_code=303)
        response.delete_cookie(
            self._cookie.name, path=self._cookie.path, domain=self._cookie.wire_domain
        )
        for name in self._extra_to_clear:
            response.delete_cookie(name, path="/", domain=self._cookie.wire_domain)
        return response

    # -- rendering -------------------------------------------------------

    @staticmethod
    def host_locale(request: Any) -> str:
        """The host's optional ``request.state.locale`` override, or ``""``.

        A host that negotiated the request language before this surface renders
        leaves the outcome on ``request.state.locale``; a host that did not has
        no such attribute on the state container, so absence answers with an
        empty string and the cookie / ``Accept-Language`` resolution stands.
        """
        return str(getattr(request.state, "locale", None) or "")

    def _page(
        self,
        request: Any,
        *,
        next_path: str,
        token: str,
        error_code: str = "",
    ) -> Any:
        """Render the login page (and its last refusal, if any)."""
        locale = self._locale.resolve(
            request.cookies.get(self._locale.cookie_name),
            request.headers.get("accept-language"),
        )
        host_locale = self.host_locale(request)
        if host_locale:
            locale = self._locale.match(host_locale) or locale
        texts = LocalLoginTexts.for_locale(locale, self._catalogue)
        status = STATUS.get(error_code, 200)
        context = {
            "title": texts.sign_in,
            "texts": texts,
            "error_code": error_code,
            "message": texts.message(error_code) if error_code else "",
            "token": token,
            "csrf_field": self._csrf.form_field,
            "next_path": next_path,
            "login_action": self._login_path,
            "logout_action": self._logout_path,
            "base_template": self._base_template,
            "locale": locale,
            "direction": LocalLoginLocale.direction(locale),
            "actor": None,
            "section": "",
            "account": None,
        }
        response = self._templates.for_locale(locale).TemplateResponse(
            request=request,
            name=TEMPLATE_NAME,
            context=context,
            status_code=status,
        )
        self._set_csrf_cookie(response, token)
        return response

    def _set_csrf_cookie(self, response: Any, token: str) -> None:
        response.set_cookie(
            self._csrf.cookie_name,
            token,
            path=self._csrf.path,
            secure=self._csrf.secure,
            samesite=self._csrf.wire_samesite,
            domain=self._csrf.wire_domain,
        )

    @staticmethod
    def _target(value: Optional[str]) -> str:
        """A local return path, or the site root.

        Only a path on this origin is honoured: an absolute URL would turn the
        login endpoint into an open redirect, and every application mounts this
        surface on its own origin anyway.
        """
        candidate = (value or "").strip()
        if candidate.startswith("/") and not candidate.startswith("//"):
            return candidate
        return "/"


__all__ = ["LocalLoginSurface", "TEMPLATE_NAME"]
