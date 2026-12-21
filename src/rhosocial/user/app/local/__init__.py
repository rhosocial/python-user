# src/rhosocial/user/app/local/__init__.py
"""The local identity system shipped with rhosocial-user.

This package provides both the backend (accounts, sessions, access tokens,
password verification, optional RBAC) and the user-facing web pages (sign-in,
sign-out, session and account self-service, step-up, administration). It
depends only on public ``rhosocial.user`` APIs and the lightweight web stack
declared by the ``local`` extra; it never imports the agentplane framework.
"""

from .settings import Settings

__all__ = ["Settings"]
