# src/rhosocial/user/identity/web/errors.py
"""The stable error codes the login surface itself emits.

The page never renders an exception string.  It names a code, the catalogue
supplies the sentence and this table supplies the status, so a failure is the
same answer in every application that mounts the surface.
"""

from __future__ import annotations

#: The credential the client sent is wrong (or the username is unknown).
INVALID_CREDENTIALS = "auth.invalid_credentials"

#: The account exists but may not sign in.
USER_DISABLED = "auth.user_disabled"

#: The write did not echo the double-submit token.
CSRF_INVALID = "auth.csrf_invalid"

#: A GET reached an endpoint that only accepts POST.
POST_REQUIRED = "http.post_required"

#: Something failed that the surface does not explain.
INTERNAL_ERROR = "common.internal_error"

#: The status each code answers with.
STATUS = {
    INVALID_CREDENTIALS: 401,
    USER_DISABLED: 403,
    CSRF_INVALID: 403,
    POST_REQUIRED: 405,
    INTERNAL_ERROR: 500,
}

__all__ = [
    "CSRF_INVALID",
    "INTERNAL_ERROR",
    "INVALID_CREDENTIALS",
    "POST_REQUIRED",
    "STATUS",
    "USER_DISABLED",
]
