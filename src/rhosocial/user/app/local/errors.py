# src/rhosocial/user/app/local/errors.py
"""Structured user-facing errors for the local application.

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


def N_(message: str) -> str:
    """Mark a message for gettext extraction; the runtime value is unchanged."""
    return message


ERROR_SPECS: dict[str, ErrorSpec] = {
    "auth.invalid_credentials": ErrorSpec(
        N_("Incorrect username or password."),
        status=401,
        title=N_("Sign-in failed"),
    ),
    "auth.throttled": ErrorSpec(
        N_("Too many sign-in attempts. Please wait and try again."),
        status=429,
        title=N_("Sign-in failed"),
    ),
    "auth.session_invalid": ErrorSpec(
        N_("Your session has expired or been revoked; please sign in again."),
        status=401,
        title=N_("Sign-in failed"),
    ),
    "auth.user_disabled": ErrorSpec(
        N_("This account is disabled."), status=403, title=N_("Sign-in failed")
    ),
    "auth.csrf_invalid": ErrorSpec(
        N_("The CSRF token is missing or mismatched."),
        status=403,
        title=N_("Forbidden"),
    ),
    "auth.step_up_required": ErrorSpec(
        N_("Please confirm your password to continue."),
        status=403,
        title=N_("Confirmation required"),
    ),
    "password.invalid": ErrorSpec(
        N_("The current password is incorrect."),
        status=403,
        title=N_("Password"),
    ),
    "password.too_short": ErrorSpec(
        N_("The password must be at least %(minimum)s characters."),
        status=400,
        title=N_("Password"),
    ),
    "permission.missing": ErrorSpec(
        N_("Missing permission %(resource)s:%(action)s."),
        status=403,
        title=N_("Forbidden"),
    ),
    "group.forbidden": ErrorSpec(
        N_("You cannot administer this group."), status=403, title=N_("Forbidden")
    ),
    "role.unknown": ErrorSpec(
        N_("The selected role is not available."), status=403, title=N_("Forbidden")
    ),
    "profile.invalid": ErrorSpec(
        N_("The profile change was rejected."), status=403, title=N_("Forbidden")
    ),
    "preference.invalid": ErrorSpec(
        N_("The preference change was rejected."),
        status=400,
        title=N_("Preferences"),
    ),
    "social.invalid": ErrorSpec(
        N_("The social account was rejected."),
        status=400,
        title=N_("Social accounts"),
    ),
    "session.unknown": ErrorSpec(
        N_("The session was not found."), status=404, title=N_("Not found")
    ),
    "token.invalid_name": ErrorSpec(
        N_("The access token name is required."),
        status=400,
        title=N_("Access tokens"),
    ),
    "token.unknown": ErrorSpec(
        N_("The access token was not found."), status=404, title=N_("Not found")
    ),
    "group.invalid": ErrorSpec(
        N_("The group change was rejected."), status=403, title=N_("Forbidden")
    ),
    "user.not_found": ErrorSpec(
        N_("User %(user_id)s was not found."), status=404, title=N_("Not found")
    ),
    "language.unsupported": ErrorSpec(
        N_("Unsupported language."), status=400, title=N_("Unsupported language")
    ),
    "http.post_required": ErrorSpec(
        N_("This action requires a POST request."),
        status=405,
        title=N_("Method not allowed"),
    ),
    "common.internal_error": ErrorSpec(
        N_("An internal error occurred. Reference: %(request_id)s."),
        status=500,
        title=N_("Internal error"),
    ),
}

DEFAULT_ERROR = "common.internal_error"

__all__ = ["DEFAULT_ERROR", "ERROR_SPECS", "ErrorSpec", "WebError"]
