# src/rhosocial/user/app/agentplane/session.py
"""The browser session: an HMAC-signed cookie, no server-side store.

The cookie carries only what a page needs to greet the user and what the
application needs to re-check authorization: the Keycloak subject, a display
name/email, an expiry, and the session's stable CSRF token. It never carries a
token, a password or a role decision -- roles are looked up from the local RBAC
graph on each request, so a revocation takes effect without waiting for a cookie
to expire.

Signed with the deployment's ``session_secret`` (HMAC-SHA256, constant-time
comparison). A tampered, truncated or expired cookie is simply "no session".
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Mapping
from typing import Any

#: Bumped when the payload shape changes; an older cookie is then ignored.
SESSION_VERSION = 2

#: The short-lived cookie that carries the in-flight OIDC state/PKCE verifier.
FLOW_VERSION = 1


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(body: str, secret: str) -> str:
    digest = hmac.new(
        secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).digest()
    return _b64encode(digest)


def _pack(payload: Mapping[str, Any], secret: str) -> str:
    body = _b64encode(
        json.dumps(dict(payload), separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    return f"{body}.{_sign(body, secret)}"


def _unpack(token: str, secret: str) -> dict[str, Any] | None:
    if not token or "." not in token:
        return None
    body, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(_sign(body, secret), signature):
        return None
    try:
        payload = json.loads(_b64decode(body))
    except (ValueError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def encode_session(
    *,
    subject: str,
    secret: str,
    ttl_seconds: int,
    name: str = "",
    email: str = "",
    csrf: str = "",
    refresh_token: str = "",
    access_exp: int = 0,
    now: float | None = None,
) -> str:
    """Build the signed session cookie value.

    ``csrf`` is the session's stable double-submit token: every page renders
    the same value and the cookie carries it, so several tabs cannot
    invalidate each other. A new login rotates it.
    """
    issued = time.time() if now is None else now
    return _pack(
        {
            "v": SESSION_VERSION,
            "sub": subject,
            "name": name,
            "email": email,
            "csrf": csrf or secrets.token_urlsafe(32),
            "refresh_token": refresh_token,
            "access_exp": access_exp,
            "iat": int(issued),
            "exp": int(issued + ttl_seconds),
        },
        secret,
    )


def decode_session(
    token: str, secret: str, *, now: float | None = None
) -> dict[str, Any] | None:
    """Verify and return the session payload, or ``None`` when it is not valid."""
    if not secret:
        return None
    payload = _unpack(token, secret)
    if payload is None or payload.get("v") != SESSION_VERSION:
        return None
    subject = payload.get("sub")
    expires = payload.get("exp")
    csrf = payload.get("csrf")
    if not isinstance(subject, str) or not subject:
        return None
    if not isinstance(csrf, str) or not csrf:
        return None
    refresh_token = payload.get("refresh_token", "")
    access_exp = payload.get("access_exp", 0)
    if not isinstance(refresh_token, str) or not isinstance(access_exp, int):
        return None
    if not isinstance(expires, int) or expires <= int(
        time.time() if now is None else now
    ):
        return None
    return payload


def encode_flow(
    *,
    state: str,
    nonce: str,
    code_verifier: str,
    secret: str,
    ttl_seconds: int = 600,
    next: str = "/",
    now: float | None = None,
) -> str:
    """Build the short-lived cookie that survives the trip to the provider."""
    issued = time.time() if now is None else now
    return _pack(
        {
            "v": FLOW_VERSION,
            "state": state,
            "nonce": nonce,
            "verifier": code_verifier,
            "next": next,
            "exp": int(issued + ttl_seconds),
        },
        secret,
    )


def decode_flow(
    token: str, secret: str, *, now: float | None = None
) -> dict[str, Any] | None:
    """Verify the in-flight flow cookie, or return ``None``."""
    if not secret:
        return None
    payload = _unpack(token, secret)
    if payload is None or payload.get("v") != FLOW_VERSION:
        return None
    expires = payload.get("exp")
    if not isinstance(expires, int) or expires <= int(
        time.time() if now is None else now
    ):
        return None
    for key in ("state", "nonce", "verifier"):
        if not isinstance(payload.get(key), str) or not payload[key]:
            return None
    return payload


__all__ = [
    "FLOW_VERSION",
    "SESSION_VERSION",
    "decode_flow",
    "decode_session",
    "encode_flow",
    "encode_session",
]
