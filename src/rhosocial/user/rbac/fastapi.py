# src/rhosocial/user/rbac/fastapi.py
"""FastAPI integration: dependency factories for permission guards.

Optional module — requires `fastapi` (``pip install fastapi``). Importing
this package never imports FastAPI; only this submodule does.

Usage:
    from rhosocial.user.rbac.fastapi import (
        require_permission, get_current_user,
    )

    app = FastAPI()

    @app.delete("/documents/{doc_id}",
                dependencies=[Depends(require_permission("delete", "doc"))])
    def delete_document(doc_id: str):
        ...
"""


from dataclasses import dataclass
from typing import Any, Mapping, Optional

from ..models.identity.models import User
from .checker import PermissionChecker

try:
    from fastapi import Depends, HTTPException, Request
except ImportError as _exc:  # pragma: no cover - exercised only without fastapi
    raise ImportError(
        "rhosocial.user.rbac.fastapi requires the 'fastapi' package. "
        "Install it with: pip install fastapi"
    ) from _exc


@dataclass(frozen=True)
class PermissionContext:
    """The request-scoped state a permission guard reads, as typed fields.

    Applications wire two things the guards consume:

    * ``app.state.permission_checker`` -- the app-wide ``PermissionChecker``;
    * ``request.state.user`` and, for an instance-level check, the target on
      ``request.state.resource_instance`` / ``request.state.resource_attrs``.

    Those keys are declared here once, so the guards read the fields of this
    object instead of probing the Starlette state containers at each call site.
    A starlette ``State`` has no declared shape, so the one place that has to
    ask "did the host set it?" is :meth:`read`.
    """

    user: Optional[User] = None
    resource_instance: Any = None
    resource_attrs: Optional[Mapping[str, Any]] = None

    @classmethod
    def read(cls, request: Request) -> "PermissionContext":
        """Read the values the application stashed on ``request.state``."""
        state = request.state
        return cls(
            user=getattr(state, "user", None),
            resource_instance=getattr(state, "resource_instance", None),
            resource_attrs=getattr(state, "resource_attrs", None),
        )

    @staticmethod
    def checker(request: Request) -> PermissionChecker:
        """The app-wide checker, created and wired when the app has none."""
        state = request.app.state
        checker = getattr(state, "permission_checker", None)
        if checker is None:
            checker = PermissionChecker()
            state.permission_checker = checker
        return checker

    def authenticated_user(self) -> User:
        """The signed-in user, or the refusal every guard answers with."""
        if not isinstance(self.user, User):
            raise HTTPException(status_code=401, detail="Not authenticated")
        return self.user


def get_checker(request: Request) -> PermissionChecker:
    """Resolve the app-wide PermissionChecker from `app.state.permission_checker`.

    Applications wire their own checker at startup:
        app.state.permission_checker = PermissionChecker(ttl_seconds=30)
    A fresh checker is created if none is configured.
    """
    return PermissionContext.checker(request)


def get_current_user(request: Request) -> User:
    """Resolve the authenticated user from `request.state.user`.

    Authentication (token parsing etc.) is out of scope; plug your auth
    middleware and stash the loaded `User` ActiveRecord on `request.state.user`.
    """
    return PermissionContext.read(request).authenticated_user()


def require_permission(action: str, resource: str):
    """FastAPI dependency factory enforcing `action` on `resource` (sync).

    Returns 403 when the decision engine denies; 401 when no user is present.
    """
    def dependency(
        request: Request,
        user: User = Depends(get_current_user),
        checker: PermissionChecker = Depends(get_checker),
    ):
        context = PermissionContext.read(request)
        if not checker.can(user, action, resource,
                           instance=context.resource_instance,
                           resource_attrs=context.resource_attrs):
            raise HTTPException(
                status_code=403,
                detail=f"Missing permission {action}:{resource}",
            )
        return True
    return Depends(dependency)


__all__ = [
    "get_checker",
    "get_current_user",
    "require_permission",
]
