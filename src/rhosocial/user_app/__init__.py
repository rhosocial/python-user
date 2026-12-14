# src/rhosocial/user_app/__init__.py
"""Default application for rhosocial-user.

The library (``rhosocial.user``) stays protocol-free; this package is the
application that binds it to shells (REST, CLI, and later MCP / web).
"""

from .app import build_application
from .settings import Settings

__all__ = ["build_application", "Settings"]
