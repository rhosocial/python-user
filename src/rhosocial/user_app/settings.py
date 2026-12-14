# src/rhosocial/user_app/settings.py
"""Deployment settings for the default user application."""

from dataclasses import dataclass
from typing import Any, Tuple


@dataclass(frozen=True)
class Settings:
    """Configuration handed to :func:`rhosocial.user_app.build_application`.

    ``connection`` is the existing tests/config-style database selector: a
    named-connection FQN (``connections.<scenario>``) or an already-built
    activerecord ``ConnectionConfig``.  The host resolves it and configures
    the library models; the application only carries it in its container.

    ``bearer_token`` is the static operator key every shell accepts in v0
    (the "ghat-style" static bearer).  ``trusted_domains`` is the host
    allow-list a shell uses when it has to build absolute links.
    """

    connection: Any = None
    bearer_token: str = ""
    trusted_domains: Tuple[str, ...] = ()
