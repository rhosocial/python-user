# src/rhosocial/user/app/local/csrf.py
"""CSRF protection for the local web shell (self-contained, no framework).

A double-submit token: the token travels in a cookie and is echoed in a form
field (or the ``X-CSRF-Token`` header). On an authenticated request the web
shell additionally binds the token to the stored session by comparing its
SHA-256 digest with ``user_sessions.csrf_hash``.

Only the standard library is used.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass


@dataclass(frozen=True)
class CsrfConfig:
    """Where the token travels and which methods must echo it."""

    cookie_name: str = "csrf_token"
    header_name: str = "X-CSRF-Token"
    form_field: str = "csrf_token"
    same_site: str = "lax"
    secure: bool = False
    methods: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})

    def issue(self) -> str:
        """Return a fresh random token."""
        return secrets.token_urlsafe(32)

    def requires_check(self, method: str) -> bool:
        return method.upper() in self.methods


def verify(cookie: str | None, presented: str | None) -> bool:
    """Constant-time comparison of the cookie token and the echoed token."""
    if not cookie or not presented:
        return False
    return secrets.compare_digest(cookie.encode("utf-8"), presented.encode("utf-8"))


def check(
    config: CsrfConfig,
    *,
    method: str,
    cookie: str | None,
    form: dict[str, str] | None = None,
    header: str | None = None,
) -> bool:
    """Validate one request's CSRF token for a write method."""
    if not config.requires_check(method):
        return True
    presented = (form or {}).get(config.form_field) or header
    return verify(cookie, presented)


def cookie_header(config: CsrfConfig, token: str) -> str:
    """A ``Set-Cookie`` value that stores the token for double submit."""
    parts = [
        f"{config.cookie_name}={token}",
        "Path=/",
        "HttpOnly",
        f"SameSite={config.same_site}",
    ]
    if config.secure:
        parts.append("Secure")
    return "; ".join(parts)


__all__ = ["CsrfConfig", "check", "cookie_header", "verify"]
