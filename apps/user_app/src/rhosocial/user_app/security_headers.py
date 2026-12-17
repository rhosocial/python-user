# apps/user_app/src/rhosocial/user_app/security_headers.py
"""The security policy every browser-facing response carries.

The policy is enforced, not reported: the shell loads no inline script, style
or event handler, keeps its assets on this origin, and the OIDC redirect to
the identity provider is a navigation rather than a script load or a form
submission, so ``script-src`` and ``form-action`` can both stay narrow.

It is a plain ASGI middleware rather than a ``BaseHTTPMiddleware`` subclass so
it also covers responses produced by mounted sub-applications and streaming
responses without buffering the body.
"""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

#: The header name browsers enforce.
CSP_HEADER = "content-security-policy"


class SecurityHeaders:
    """Attach the policy to every HTTP response that does not state one."""

    CSP = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
        "object-src 'none'"
    )

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                # A handler that already decided on a policy keeps it.
                if CSP_HEADER not in headers:
                    headers[CSP_HEADER] = self.CSP
            await send(message)

        await self.app(scope, receive, send_with_header)
