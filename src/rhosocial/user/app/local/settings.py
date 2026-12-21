# src/rhosocial/user/app/local/settings.py
"""Deployment settings for the local user application."""

from dataclasses import dataclass, field
from typing import Any, Tuple


@dataclass(frozen=True)
class Settings:
    """Configuration handed to :func:`create_web_app`.

    ``connection`` is the activerecord connection selector: a named-connection
    FQN or an already-built ``ConnectionConfig``. ``bearer_token`` is the
    optional static operator key accepted by the local API shell.
    ``session_secret`` signs nothing secret-bearing when left empty: cookies
    carry opaque random tokens whose hashes live in the database. It is kept
    for deployments that want signed session cookies.
    """

    connection: Any = None
    bearer_token: str = field(default="", repr=False)
    trusted_domains: Tuple[str, ...] = ()
    identity_system: str = "local"

    # --- session ------------------------------------------------------------
    session_secret: str = field(default="", repr=False)
    session_cookie: str = "RHOSOCIAL_SESSION"
    session_secure: bool = True
    session_ttl_seconds: int = 3600
    cookie_domain: str = ""
    csrf_cookie: str = "csrf_token"

    # --- password policy ----------------------------------------------------
    password_min_length: int = 8
    login_max_failures: int = 5
    login_window_seconds: int = 900
    login_lockout_seconds: int = 300
    step_up_ttl_seconds: int = 900

    # --- access tokens ------------------------------------------------------
    access_token_ttl_seconds: int = 0  # 0 means no default expiry

    # --- language policy ----------------------------------------------------
    locale_mode: str = "auto"
    locale: str = "en"
    locales_extra: str = ""

    def __post_init__(self) -> None:
        if self.identity_system != "local":
            raise ValueError("local application only supports identity_system='local'")
