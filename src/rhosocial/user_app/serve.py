# src/rhosocial/user_app/serve.py
"""Zero-argument application factory for container entrypoints.

:func:`rhosocial.user_app.build_application` takes a :class:`Settings` object,
while ``agentplane-admin`` resolves ``--app module:attribute`` to a callable and
calls it with no arguments.  This module is that seam: it reads the deployment
environment and hands the result to the factory, so the image needs no bespoke
launcher.

    agentplane-admin --app rhosocial.user_app.serve:from_environment \
        runserver --host 0.0.0.0 --port 8000

Only the deployment's own variables are read; nothing is defaulted that would
silently point at the wrong database or accept an empty credential.
"""

from __future__ import annotations

import os
from typing import Tuple
from urllib.parse import urlsplit

from rhosocial.agentplane.application.async_ import AsyncApplication

from .app import build_application
from .settings import Settings


def _trusted_domains() -> Tuple[str, ...]:
    """Hosts a shell may build absolute links for.

    ``USER_TRUSTED_DOMAINS`` (comma separated) wins; otherwise the host of
    ``USER_PUBLIC_URL`` is used, which is what the stack sets.
    """
    configured = os.environ.get("USER_TRUSTED_DOMAINS", "")
    if configured:
        return tuple(part.strip() for part in configured.split(",") if part.strip())
    public = os.environ.get("USER_PUBLIC_URL", "").strip()
    host = urlsplit(public).netloc if public else ""
    return (host,) if host else ()


def from_environment() -> AsyncApplication:
    """Build the default application from ``USER_*`` environment variables.

    ``USER_CONNECTION`` is the database selector the host resolves (a named
    connection FQN or a built ``ConnectionConfig``); ``USER_STATIC_BEARER`` is
    the development-only operator key the stack maps from
    ``AGENTPLANE_STATIC_BEARER``.  Both are passed through unchanged -- the
    application validates them, not this factory.
    """
    return build_application(
        Settings(
            connection=os.environ.get("USER_CONNECTION") or None,
            bearer_token=os.environ.get("USER_STATIC_BEARER", ""),
            trusted_domains=_trusted_domains(),
        )
    )


__all__ = ["from_environment"]
