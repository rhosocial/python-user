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


from ..identity.models import User
from .checker import PermissionChecker

try:
    from fastapi import Depends, HTTPException, Request
except ImportError as _exc:  # pragma: no cover - exercised only without fastapi
    raise ImportError(
        "rhosocial.user.rbac.fastapi requires the 'fastapi' package. "
        "Install it with: pip install fastapi"
    ) from _exc


def get_checker(request: Request) -> PermissionChecker:
    """Resolve the app-wide PermissionChecker from `app.state.permission_checker`.

    Applications wire their own checker at startup:
        app.state.permission_checker = PermissionChecker(ttl_seconds=30)
    A fresh checker is created if none is configured.
    """
    checker = getattr(request.app.state, "permission_checker", None)
    if checker is None:
        checker = PermissionChecker()
        request.app.state.permission_checker = checker
    return checker


def get_current_user(request: Request) -> User:
    """Resolve the authenticated user from `request.state.user`.

    Authentication (token parsing etc.) is out of scope; plug your auth
    middleware and stash the loaded `User` ActiveRecord on `request.state.user`.
    """
    user = getattr(request.state, "user", None)
    if not isinstance(user, User):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


def require_permission(action: str, resource: str):
    """FastAPI dependency factory enforcing `action` on `resource` (sync).

    Returns 403 when the decision engine denies; 401 when no user is present.
    """
    def dependency(
        request: Request,
        user: User = Depends(get_current_user),
        checker: PermissionChecker = Depends(get_checker),
    ):
        instance = getattr(request.state, "resource_instance", None)
        attrs = getattr(request.state, "resource_attrs", None)
        if not checker.can(user, action, resource,
                           instance=instance, resource_attrs=attrs):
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
