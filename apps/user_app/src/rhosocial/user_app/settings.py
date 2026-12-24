# apps/user_app/src/rhosocial/user_app/settings.py
"""Deployment settings for the default user application."""

from dataclasses import dataclass
from typing import Any, Tuple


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
    id the web shell runs the authorization-code + PKCE flow; without them it
    refuses to log anyone in rather than inventing a local password form.
    ``session_secret`` signs the session cookie -- it must be a deployment
    secret, never a default.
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
