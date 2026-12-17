# apps/user_app/src/rhosocial/user_app/security_headers.py
"""Report-only security headers for the default application.

The policy is deliberately shipped in report-only mode first: a strict
``script-src 'self'`` is a claim about every page this application renders, and
a violation report is cheaper than breaking a page in production. Once the
reports stay quiet the same policy can be promoted to an enforcing header
without touching the templates again.

The OIDC redirect to the identity provider is a navigation, not a script load
or a form submission, so it is not covered by ``script-src`` or
``form-action``; ``form-action`` therefore stays at ``'self'``.
"""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

#: The header name; the report-only variant never blocks anything by itself.
CSP_REPORT_ONLY_HEADER = "content-security-policy-report-only"


class SecurityHeaders:
    """Attach the report-only policy to every HTTP response.

    It is a plain ASGI middleware rather than a ``BaseHTTPMiddleware``
    subclass so it also covers responses produced by mounted sub-applications
    and streaming responses without buffering the body.
    """

    CSP_REPORT_ONLY = (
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
                if CSP_REPORT_ONLY_HEADER not in headers:
                    headers[CSP_REPORT_ONLY_HEADER] = self.CSP_REPORT_ONLY
            await send(message)

        await self.app(scope, receive, send_with_header)
