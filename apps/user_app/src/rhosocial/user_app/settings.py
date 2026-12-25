# apps/user_app/src/rhosocial/user_app/settings.py
"""Deployment settings for the default user application."""

import logging
import os
from dataclasses import dataclass
from typing import Any, Tuple

logger = logging.getLogger(__name__)


class EnvironmentNames:
    """The ``<BRAND>_<APP>_<FIELD>`` names this deployment reads (rule 5).

    ``<BRAND>`` is a deployment-wide bootstrap value, not a compile-time
    constant: one read of ``APP_BRAND`` (default ``RHOSOCIAL``) composes every
    other name, so a deployment running under another brand (say ``ACME``)
    supplies ``ACME_USER_SESSION_COOKIE`` without patching code.  ``<APP>`` is
    fixed (``USER``) and ``<FIELD>`` is the settings field name, upper-cased.

    The brand segment keeps the variables out of the POSIX ``USER`` namespace
    and the application segment says which service owns them.  A rename ships
    an alias for one release: :meth:`read` prefers the branded name, falls back
    to the previous ``<APP>_<FIELD>`` spelling, and logs once per name so an
    operator can see which deployment still uses it.
    """

    APP = "USER"
    DEFAULT_BRAND = "RHOSOCIAL"
    #: The one variable that is not itself branded; it composes the others.
    BRAND_VARIABLE = "APP_BRAND"

    def __init__(self, brand: str = "") -> None:
        self._brand = brand.strip() or self.DEFAULT_BRAND
        self._aliases: set = set()

    @classmethod
    def from_environment(cls) -> "EnvironmentNames":
        """Read ``APP_BRAND`` once and compose every other name from it."""
        return cls(os.environ.get("APP_BRAND", "") or cls.DEFAULT_BRAND)

    @property
    def brand(self) -> str:
        """The brand this deployment runs under."""
        return self._brand

    def key(self, field: str) -> str:
        """The branded name of one settings field."""
        return f"{self._brand}_{self.APP}_{field}"

    def legacy(self, field: str) -> str:
        """The pre-brand name, accepted as an alias for one release."""
        return f"{self.APP}_{field}"

    def read(self, field: str, default: str = "") -> str:
        """The branded value, or its one-release legacy alias, or ``default``.

        The branded name wins whenever it is set; the alias is read once per
        name and logged so it can be dropped from the deployment.
        """
        branded = os.environ.get(self.key(field))
        if branded is not None:
            return branded
        value = os.environ.get(self.legacy(field))
        if value is not None:
            alias = self.legacy(field)
            if alias not in self._aliases:
                self._aliases.add(alias)
                logger.warning(
                    "environment variable %s is the pre-brand name; set %s instead",
                    alias,
                    self.key(field),
                )
            return value
        return default


@dataclass(frozen=True)
class Settings:
    """Configuration handed to :func:`rhosocial.user_app.build_application`.

    ``connection`` is the existing tests/config-style database selector: a
    named-connection FQN (``connections.<scenario>``) or an already-built
    activerecord ``ConnectionConfig``.  The application's web host resolves it
    and configures the library models.

    ``bearer_token`` is the static operator key the REST and CLI shells accept
    (the "ghat-style" static bearer).  ``trusted_domains`` is the host
    allow-list a shell uses when it has to build absolute links.

    The OIDC fields configure the browser login.  With an issuer and a client
    id the web shell runs the authorization-code + PKCE flow; with neither,
    a standalone deployment falls back to the username/password form
    (``login_mode="auto"``). ``login_mode`` may pin either one.
    ``session_secret`` signs the session cookie -- it must be a deployment
    secret, never a default.

    Every field also has an environment form, composed by
    :class:`EnvironmentNames` as ``<BRAND>_USER_<FIELD>`` (``<FIELD>`` being
    the field name upper-cased), so a deployment supplies
    ``RHOSOCIAL_USER_SESSION_COOKIE`` by default and ``ACME_USER_SESSION_COOKIE``
    under ``APP_BRAND=ACME``.  The pre-brand ``USER_<FIELD>`` spelling stays a
    one-release alias.  Browser cookie *names* keep their shared defaults
    (``RHOSOCIAL_SESSION``, ``RHOSOCIAL_ACCESS``, ``csrf_token``) because every
    surface of one site must agree on them.
    """

    connection: Any = None
    bearer_token: str = ""
    trusted_domains: Tuple[str, ...] = ()

    # --- Keycloak OIDC (web login) -----------------------------------------
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    #: Defaults to ``https://<trusted_domains[0]>/auth/callback``.
    oidc_redirect_uri: str = ""
    oidc_scopes: Tuple[str, ...] = ("openid", "profile", "email")
    #: ``acr_values`` requested by /auth/step-up (empty: no acr request).
    step_up_acr: str = ""

    # --- Keycloak Admin API (account lifecycle) ----------------------------
    keycloak_admin_url: str = ""
    keycloak_admin_realm: str = "rhosocial"
    keycloak_admin_auth_realm: str = ""
    keycloak_admin_client_id: str = ""
    keycloak_admin_client_secret: str = ""
    keycloak_admin_username: str = ""
    keycloak_admin_password: str = ""
    keycloak_admin_timeout: float = 5.0

    # --- tracker local directory sync --------------------------------------
    tracker_sync_url: str = ""
    tracker_sync_token: str = ""
    tracker_sync_timeout: float = 5.0

    #: Optional first administrator: a Keycloak subject or e-mail that receives
    #: ``identity_admin`` on first login. Empty means no automatic grant; an
    #: operator must assign the role explicitly.
    bootstrap_admin_sub: str = ""
    bootstrap_admin_email: str = ""

    # --- session cookie -----------------------------------------------------
    session_secret: str = ""
    #: How people sign in: ``oidc`` (the default) runs the Keycloak flow;
    #: ``local`` serves the username/password form of a standalone
    #: (single-user or temporary) deployment; ``auto`` picks ``local`` when no
    #: issuer and client id are configured and ``oidc`` otherwise.
    login_mode: str = "oidc"
    session_cookie: str = "RHOSOCIAL_SESSION"
    #: A second HttpOnly cookie carrying the Keycloak access token. The tracker
    #: (a separate resource server) verifies it locally; it cannot verify the
    #: local HMAC session above.
    access_cookie: str = "RHOSOCIAL_ACCESS"
    #: The double-submit CSRF cookie. It travels with the session cookie, so
    #: another surface of the same site (console, cms, tracker) reads the same
    #: name: each of them configures it, and the default is the framework's
    #: ``CsrfConfig.cookie_name``.
    csrf_cookie: str = "csrf_token"
    #: The cookie Domain= value; empty keeps cookies host-only. A console on
    #: another host of the same site needs the shared parent domain. It applies
    #: to the CSRF cookie as well, not just to the two session cookies -- a
    #: host-only token would not be read by the sibling surfaces.
    cookie_domain: str = ""

    #: Language policy: ``auto`` negotiates (cookie, Accept-Language), ``fixed``
    #: serves one language and hides every choice. ``locales_extra`` adds
    #: catalogue directories.
    locale_mode: str = "auto"
    locale: str = "en"
    locales_extra: str = ""

    session_secure: bool = True
    session_ttl_seconds: int = 3600

    @property
    def local_login(self) -> bool:
        """Whether the username/password form is the configured sign-in.

        ``local`` and ``oidc`` pin the mode. ``auto`` means: OIDC when this
        deployment names an issuer and a client id, the local form otherwise,
        so a standalone install needs no extra switch.
        """
        mode = (self.login_mode or "oidc").strip().lower()
        if mode == "local":
            return True
        if mode == "auto":
            return not (self.oidc_issuer and self.oidc_client_id)
        return False
