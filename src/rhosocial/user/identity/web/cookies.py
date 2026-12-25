# src/rhosocial/user/identity/web/cookies.py
"""The cookie one standalone sign-in writes, as an injected value object.

Every attribute is *required*.  A default here would be a deployment value
compiled into the library, which is exactly what the configuration-shape rule
forbids: the host application's settings module owns the cookie name, its
``Secure`` flag and its lifetime, and hands them over.  The defaults a host
wants live in its own settings module, next to the environment variables it
reads.

Host-only is the shape the mounting applications need: each application serves
this surface on its own origin, so no ``Domain=`` is emitted unless the host
passes one deliberately.
"""

from __future__ import annotations

from dataclasses import dataclass

#: The ``SameSite`` values a browser accepts.
SAME_SITE_VALUES = ("lax", "strict", "none")


@dataclass(frozen=True)
class LocalLoginCookie:
    """Where the signed session cookie travels and how it is set.

    ``name``      the cookie's name; every surface of one site must agree on it.
    ``secure``    the ``Secure`` attribute (false only for local HTTP debug).
    ``samesite``  ``lax`` / ``strict`` / ``none``.
    ``path``      the cookie path, normally ``/``.
    ``max_age``   lifetime in seconds; the session codec signs the same window.
    ``domain``    ``Domain=``; empty keeps the cookie host-only.
    """

    name: str
    secure: bool
    samesite: str
    path: str
    max_age: int
    domain: str = ""

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("the session cookie needs a name")
        if self.samesite.lower() not in SAME_SITE_VALUES:
            raise ValueError(f"samesite must be one of {SAME_SITE_VALUES}")
        if not self.path.startswith("/"):
            raise ValueError("the cookie path must be absolute")
        if self.max_age <= 0:
            raise ValueError("max_age must be positive")
        if self.samesite.lower() == "none" and not self.secure:
            raise ValueError("SameSite=None requires Secure")

    @property
    def wire_samesite(self) -> str:
        """The spelling ``Response.set_cookie`` accepts."""
        return self.samesite.lower()

    @property
    def wire_domain(self) -> str | None:
        """``Domain=`` for the response, or ``None`` for a host-only cookie."""
        return self.domain or None
