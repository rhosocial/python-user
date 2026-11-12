# src/rhosocial/user/rbac/__init__.py
"""RBAC authorization subsystem (core).

This package owns the authorization graph: Role / Permission, the join
tables, the decision engine (checker), ABAC conditions and policy I/O.

Optional modules register on import and are not part of the core:

    from rhosocial.user.rbac import groups   # RBAC1 group inheritance
    from rhosocial.user.rbac import rebac    # relation tuples (Zanzibar)
    from rhosocial.user.rbac import audits   # permission decision log
"""

from .models import (
    Role, AsyncRole,
    Permission, AsyncPermission,
    UserRole, AsyncUserRole,
    RolePermission, AsyncRolePermission,
)
from .checker import PermissionChecker, AsyncPermissionChecker
from .policy import export_policy, import_policy

__all__ = [
    "Role", "AsyncRole",
    "Permission", "AsyncPermission",
    "UserRole", "AsyncUserRole",
    "RolePermission", "AsyncRolePermission",
    "PermissionChecker", "AsyncPermissionChecker",
    "export_policy", "import_policy",
]
