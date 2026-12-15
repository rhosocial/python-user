# src/rhosocial/user_app/errors.py
"""Structured user-facing errors.

The domain and the web adapter never hand a translated sentence to the
presentation layer. They name a stable code and its parameters; the template
layer looks the code up in the active catalogue. A missing code falls back to a
generic internal error, so a new failure can never leak an exception string.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class ErrorSpec:
    """Presentation fallback for one stable error code."""

    message: str
    status: int = 400
    title: str = "Request rejected"


@dataclass(frozen=True)
class WebError(Exception):
    """A failure the web adapter can render without inventing prose."""

    code: str
    params: Mapping[str, Any] = field(default_factory=dict)
    status: int | None = None


ERROR_SPECS: dict[str, ErrorSpec] = {
    "auth.oidc_not_configured": ErrorSpec(
        "OIDC login is not configured.", status=503, title="Sign-in failed"
    ),
    "auth.provider_refused": ErrorSpec(
        "The identity provider refused the login.", title="Sign-in failed"
    ),
    "auth.provider_error": ErrorSpec(
        "The identity provider could not complete the login.", title="Sign-in failed"
    ),
    "auth.callback_incomplete": ErrorSpec(
        "The callback is missing code or state.", title="Sign-in failed"
    ),
    "auth.state_invalid": ErrorSpec(
        "The login state is invalid or expired.", title="Sign-in failed"
    ),
    "auth.nonce_mismatch": ErrorSpec(
        "The ID token does not match this login.", title="Sign-in failed"
    ),
    "auth.user_disabled": ErrorSpec(
        "This account is disabled.", status=403, title="Sign-in failed"
    ),
    "auth.csrf_invalid": ErrorSpec(
        "The CSRF token is missing or mismatched.", status=403, title="Forbidden"
    ),
    "permission.missing": ErrorSpec(
        "Missing permission %(resource)s:%(action)s.", status=403, title="Forbidden"
    ),
    "group.forbidden": ErrorSpec(
        "You cannot administer this group.", status=403, title="Forbidden"
    ),
    "role.unknown": ErrorSpec(
        "The selected role is not available.", status=403, title="Forbidden"
    ),
    "profile.invalid": ErrorSpec(
        "The profile change was rejected.", status=403, title="Forbidden"
    ),
    "group.invalid": ErrorSpec(
        "The group change was rejected.", status=403, title="Forbidden"
    ),
    "user.not_found": ErrorSpec(
        "User %(user_id)s was not found.", status=404, title="Not found"
    ),
    "language.unsupported": ErrorSpec(
        "Unsupported language.", status=400, title="Unsupported language"
    ),
    "http.post_required": ErrorSpec(
        "This action requires a POST request.", status=405, title="Method not allowed"
    ),
    "common.internal_error": ErrorSpec(
        "An internal error occurred. Reference: %(request_id)s.",
        status=500,
        title="Sign-in failed",
    ),
}

DEFAULT_ERROR = "common.internal_error"

__all__ = ["DEFAULT_ERROR", "ERROR_SPECS", "ErrorSpec", "WebError"]
