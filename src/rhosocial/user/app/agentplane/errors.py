# src/rhosocial/user/app/agentplane/errors.py
"""Structured errors for the agentplane application.

The generic local error vocabulary is reused verbatim; this module only adds
the codes that belong to the Keycloak/OIDC adapter.
"""

from rhosocial.user.app.local.errors import (
    DEFAULT_ERROR,
)
from rhosocial.user.app.local.errors import ERROR_SPECS as _LOCAL_ERROR_SPECS
from rhosocial.user.app.local.errors import N_, ErrorSpec, WebError

#: A copy: importing the agentplane shell must not change the local
#: application's vocabulary in the same process.
ERROR_SPECS = dict(_LOCAL_ERROR_SPECS)
ERROR_SPECS.update(
    {
        "auth.oidc_not_configured": ErrorSpec(
            N_("OIDC login is not configured."),
            status=503,
            title=N_("Sign-in failed"),
        ),
        "auth.provider_refused": ErrorSpec(
            N_("The identity provider refused the login."),
            title=N_("Sign-in failed"),
        ),
        "auth.provider_error": ErrorSpec(
            N_("The identity provider could not complete the login."),
            title=N_("Sign-in failed"),
        ),
        "auth.callback_incomplete": ErrorSpec(
            N_("The callback is missing code or state."),
            title=N_("Sign-in failed"),
        ),
        "auth.state_invalid": ErrorSpec(
            N_("Your sign-in has expired; please sign in again."),
            title=N_("Sign-in failed"),
        ),
        "auth.nonce_mismatch": ErrorSpec(
            N_("The ID token does not match this login."),
            title=N_("Sign-in failed"),
        ),
        "keycloak.admin_unavailable": ErrorSpec(
            N_("Keycloak administration is unavailable."),
            status=503,
            title=N_("Unavailable"),
        ),
    }
)

__all__ = ["DEFAULT_ERROR", "ERROR_SPECS", "ErrorSpec", "N_", "WebError"]
