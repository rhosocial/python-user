# src/rhosocial/user/identity/web/__init__.py
"""The reusable standalone login surface (optional ``[web]`` extra).

    from rhosocial.user.identity.web import (
        LocalLoginCookie, LocalLoginCsrf, LocalLoginLocale, LocalLoginSurface,
    )

    surface = LocalLoginSurface(
        usernames=..., passwords=..., accounts=...,
        secret=settings.session_secret,
        cookie=LocalLoginCookie(
            name=settings.session_cookie, secure=settings.session_secure,
            samesite="lax", path="/", max_age=settings.session_ttl_seconds,
        ),
        csrf=LocalLoginCsrf(
            cookie_name=settings.csrf_cookie, form_field="csrf_token",
            same_site="lax", secure=settings.session_secure,
        ),
        templates=templates_for_locale,      # callable, Jinja2Templates or a directory
        base_template="base.html",
        locale=LocalLoginLocale(cookie_name=settings.locale_cookie),
    )
    app.include_router(surface.router)

FastAPI, Jinja2 and Babel are optional: this package imports them only inside
the calls that need them, so ``import rhosocial.user.identity.web`` works in a
process that installed neither.  Installing them is what the ``[web]`` extra
does.
"""

from .catalogue import LocalLoginCatalogue, LocalLoginTexts
from .cookies import LocalLoginCookie
from .csrf import LocalLoginCsrf
from .locale import LocalLoginLocale
from .seams import (
    LocalPasswordCheck,
    LocalProfileUsernameLookup,
    PasswordCheck,
    UsernameLookup,
)
from .surface import LocalLoginSurface
from .templates import LocalLoginTemplates

__all__ = [
    "LocalLoginCatalogue",
    "LocalLoginCookie",
    "LocalLoginCsrf",
    "LocalLoginLocale",
    "LocalLoginSurface",
    "LocalLoginTemplates",
    "LocalLoginTexts",
    "LocalPasswordCheck",
    "LocalProfileUsernameLookup",
    "PasswordCheck",
    "UsernameLookup",
]
