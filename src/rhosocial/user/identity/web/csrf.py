# src/rhosocial/user/identity/web/csrf.py
"""Double-submit CSRF for the login surface, with no framework import.

The token is random, never bound to a user, and checked only on write methods:
CSRF answers "this form came from our own page", not "who is signing in".

This module repeats the shape of ``rhosocial.agentplane.security.csrf``
deliberately.  The library core has no dependency on the framework, and the
login surface must work in a process that has only FastAPI installed.  What it
must *not* repeat is a different algorithm: the cookie is the same shared
``csrf_token`` name (as a host configures it) and the check is a constant-time
comparison of cookie and echoed field, so a token minted here is accepted by the
host's own forms and vice versa.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Mapping, Optional


@dataclass(frozen=True)
class LocalLoginCsrf:
    """Where the token travels and how the cookie is set.

    ``cookie_name``  the double-submit cookie; the host configures it so every
                     surface of the site reads the same name.
    ``form_field``   the hidden input the form echoes.
    ``same_site``    the cookie's ``SameSite`` attribute.
    ``secure``       the cookie's ``Secure`` attribute.
    ``domain``       ``Domain=``; empty keeps it host-only.
    ``path``         the cookie path.
    ``methods``      methods that must echo the token.
    """

    cookie_name: str
    form_field: str
    same_site: str
    secure: bool
    domain: str = ""
    path: str = "/"
    header_name: str = "X-CSRF-Token"
    methods: frozenset = field(
        default_factory=lambda: frozenset({"POST", "PUT", "PATCH", "DELETE"})
    )

    def __post_init__(self) -> None:
        if not self.cookie_name or not self.form_field:
            raise ValueError("CSRF needs a cookie name and a form field")
        if self.same_site.lower() not in ("lax", "strict", "none"):
            raise ValueError("same_site must be lax / strict / none")
        if not self.path.startswith("/"):
            raise ValueError("the CSRF cookie path must be absolute")

    @property
    def wire_samesite(self) -> str:
        return self.same_site.lower()

    @property
    def wire_domain(self) -> Optional[str]:
        return self.domain or None

    def issue(self) -> str:
        """A fresh random token (the surface sets it as the cookie)."""
        return secrets.token_urlsafe(32)

    def requires_check(self, method: str) -> bool:
        return method.upper() in self.methods

    def presented(
        self, *, header: Optional[str], form: Optional[Mapping[str, str]]
    ) -> Optional[str]:
        """The token the client echoed: header first, then the form field."""
        if header:
            return header
        if form:
            return form.get(self.form_field)
        return None

    def check(
        self,
        *,
        method: str,
        cookie: Optional[str],
        header: Optional[str] = None,
        form: Optional[Mapping[str, str]] = None,
    ) -> bool:
        """Reads always pass; writes must echo the cookie in constant time."""
        if not self.requires_check(method):
            return True
        presented = self.presented(header=header, form=form)
        if not cookie or not presented:
            return False
        return secrets.compare_digest(cookie, presented)
