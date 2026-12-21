# src/rhosocial/user/app/agentplane/bootstrap.py
"""Backend binding for the agentplane application.

The model list and backend resolution are shared with the local application;
the agentplane shell re-exports them so its deployment code keeps a stable
module path.
"""

from rhosocial.user.app.local.bootstrap import (
    ASYNC_MODELS,
    async_backend_for,
    configure_async_models,
    resolve_connection,
)

__all__ = [
    "ASYNC_MODELS",
    "async_backend_for",
    "configure_async_models",
    "resolve_connection",
]
