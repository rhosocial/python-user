# apps/user_app/src/rhosocial/user_app/oidc.py
"""Keycloak OIDC client: authorization code + PKCE, local ID-token verification.

The application is a *client* here, not a resource server: Keycloak owns the
login form, credentials and 2FA, and what comes back is a short-lived token
whose signature is checked against the realm's JWKS (cached, no issuer call on
the request path). Nothing in this module stores a password.

Only the standard endpoints are used: ``authorization_endpoint``,
``token_endpoint`` and ``end_session_endpoint`` from the issuer's discovery
document. The client is public by default (PKCE, no secret); a confidential
client can supply one.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx
from rhosocial.agentplane.security.keycloak import AsyncKeycloakResolver, KeycloakConfig


class OidcError(RuntimeError):
    """The provider refused a step of the flow, or answered malformed data."""


@dataclass(frozen=True)
class OidcConfig:
    """Everything the flow needs from the deployment."""

    issuer: str
    client_id: str
    client_secret: str = ""
    redirect_uri: str = ""
    scopes: tuple[str, ...] = ("openid", "profile", "email")

    def __post_init__(self) -> None:
        if not self.issuer:
            raise ValueError("oidc issuer is required")
        if not self.client_id:
            raise ValueError("oidc client_id is required")


@dataclass(frozen=True)
class LoginResult:
    """What the callback needs after a successful exchange."""

    subject: str
    claims: Mapping[str, Any]
    id_token: str = ""
    access_token: str = ""
    refresh_token: str = ""
    expires_in: int = 0


@dataclass(frozen=True)
class RefreshedTokens:
    """A refresh response; ``refresh_token`` may be rotated."""

    access_token: str
    refresh_token: str
    expires_in: int
    id_token: str = ""
    claims: Mapping[str, Any] = field(default_factory=dict)
    subject: str = ""


def new_state() -> str:
    """An unguessable ``state`` value (also used as the flow-cookie nonce)."""
    return secrets.token_urlsafe(32)


def new_nonce() -> str:
    """An unguessable ``nonce`` bound into the ID token."""
    return secrets.token_urlsafe(32)


def new_code_verifier() -> str:
    """A PKCE verifier: 43-128 characters from the unreserved set."""
    return secrets.token_urlsafe(64)


def code_challenge(verifier: str) -> str:
    """S256 challenge for *verifier* (base64url, no padding)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


#: ``id_token -> claims``, injectable so tests do not need a real JWKS.
TokenVerifier = Callable[[str], Awaitable[Mapping[str, Any]]]


class KeycloakOidcClient:
    """Authorization-code + PKCE flow against one Keycloak realm."""

    def __init__(
        self,
        config: OidcConfig,
        *,
        http: Any = None,
        verify_id_token: TokenVerifier | None = None,
    ) -> None:
        self.config = config
        self._http = http
        self._owns_http = http is None
        self._discovery: dict[str, Any] | None = None
        self._resolver: AsyncKeycloakResolver | None = None
        self._verify = verify_id_token

    # --- endpoints ----------------------------------------------------------

    @property
    def http(self) -> Any:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=10.0)
        return self._http

    async def discovery(self) -> dict[str, Any]:
        """The issuer's discovery document, cached for the process."""
        if self._discovery is None:
            url = self.config.issuer.rstrip("/") + "/.well-known/openid-configuration"
            response = await self.http.get(url)
            if response.status_code != 200:
                raise OidcError(f"discovery failed: HTTP {response.status_code}")
            document = response.json()
            for key in ("authorization_endpoint", "token_endpoint"):
                if not document.get(key):
                    raise OidcError(f"discovery document has no {key}")
            self._discovery = document
        return self._discovery

    async def authorization_url(
        self,
        *,
        state: str,
        nonce: str,
        code_verifier: str,
        acr_values: str | None = None,
        prompt: str | None = None,
        max_age: int | None = None,
        ui_locales: str | None = None,
    ) -> str:
        """Where the browser goes to log in.

        ``acr_values`` asks the issuer for a specific authentication context
        (MFA, for example); ``prompt``/``max_age`` force a fresh authentication
        instead of reusing the provider session. They are the step-up knobs.
        """
        document = await self.discovery()
        params = {
            "response_type": "code",
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "scope": " ".join(self.config.scopes),
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge(code_verifier),
            "code_challenge_method": "S256",
        }
        if acr_values:
            params["acr_values"] = acr_values
        if prompt:
            params["prompt"] = prompt
        if max_age is not None:
            params["max_age"] = str(max_age)
        if ui_locales:
            # A hint, not a control: the issuer shows the login page in the
            # first of these it has, and the person can still change it there.
            params["ui_locales"] = ui_locales
        return f"{document['authorization_endpoint']}?{urlencode(params)}"

    async def end_session_url(self) -> str:
        """Where the browser goes to end the Keycloak session, when supported."""
        document = await self.discovery()
        endpoint = document.get("end_session_endpoint")
        if not endpoint:
            raise OidcError("the issuer publishes no end_session_endpoint")
        return str(endpoint)

    # --- token exchange -----------------------------------------------------

    async def exchange(self, *, code: str, code_verifier: str) -> LoginResult:
        """Redeem the authorization code and verify the ID token."""
        document = await self.discovery()
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.config.redirect_uri,
            "client_id": self.config.client_id,
            "code_verifier": code_verifier,
        }
        if self.config.client_secret:
            form["client_secret"] = self.config.client_secret
        response = await self.http.post(document["token_endpoint"], data=form)
        if response.status_code != 200:
            raise OidcError(f"token exchange failed: HTTP {response.status_code}")
        body = response.json()
        if body.get("error"):
            raise OidcError(f"token exchange refused: {body['error']}")
        id_token = str(body.get("id_token") or "")
        if not id_token:
            raise OidcError("token response has no id_token")
        claims = await self.verify(id_token)
        subject = claims.get("sub")
        if not subject:
            raise OidcError("ID token has no subject")
        return LoginResult(
            subject=str(subject),
            claims=claims,
            id_token=id_token,
            access_token=str(body.get("access_token") or ""),
            refresh_token=str(body.get("refresh_token") or ""),
            expires_in=int(body.get("expires_in") or 0),
        )

    async def refresh(self, refresh_token: str) -> "RefreshedTokens":
        """Exchange a refresh token for a new access token.

        Keycloak may rotate the refresh token; the caller must persist whatever
        comes back. The returned ID token, when present, is verified and must
        still name the same subject.
        """
        if not refresh_token:
            raise OidcError("no refresh token")
        document = await self.discovery()
        form = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.config.client_id,
        }
        if self.config.client_secret:
            form["client_secret"] = self.config.client_secret
        response = await self.http.post(document["token_endpoint"], data=form)
        if response.status_code != 200:
            raise OidcError(f"token refresh failed: HTTP {response.status_code}")
        body = response.json()
        if body.get("error"):
            raise OidcError(f"token refresh refused: {body['error']}")
        access_token = str(body.get("access_token") or "")
        if not access_token:
            raise OidcError("refresh response has no access token")
        expires_in = int(body.get("expires_in") or 0)
        id_token = str(body.get("id_token") or "")
        claims: Mapping[str, Any] = {}
        subject = ""
        if id_token:
            claims = await self.verify(id_token)
            subject = str(claims.get("sub") or "")
        return RefreshedTokens(
            access_token=access_token,
            refresh_token=str(body.get("refresh_token") or refresh_token),
            expires_in=expires_in,
            id_token=id_token,
            claims=claims,
            subject=subject,
        )

    async def verify(self, id_token: str) -> Mapping[str, Any]:
        """Verify the ID token locally and return its claims."""
        if self._verify is not None:
            return await self._verify(id_token)
        if self._resolver is None:
            self._resolver = AsyncKeycloakResolver(
                KeycloakConfig(
                    issuer=self.config.issuer, audience=self.config.client_id
                )
            )
        principal = await self._resolver.resolve(id_token)
        if principal is None:
            raise OidcError("ID token did not verify")
        return principal.claims

    async def aclose(self) -> None:
        """Close what this client opened (the injected HTTP client stays)."""
        if self._resolver is not None:
            await self._resolver.aclose()
        if self._owns_http and self._http is not None:
            await self._http.aclose()
            self._http = None


__all__ = [
    "KeycloakOidcClient",
    "LoginResult",
    "OidcConfig",
    "OidcError",
    "RefreshedTokens",
    "code_challenge",
    "new_code_verifier",
    "new_nonce",
    "new_state",
]
