# src/rhosocial/user/rbac/models.py
"""RBAC core models — roles, permissions and their assignments.

- ``Role`` / ``Permission`` are global entities with unique names;
- ``UserRole`` / ``RolePermission`` are composite-PK join tables, so the
  database itself prevents duplicate assignments;
- ``Permission`` carries an optional ``instance_id`` (object-level / RBAC2)
  and an ``effect`` ("allow" | "deny") for deny-precedence, plus an optional
  ABAC ``condition``.

Optional modules extend this core and register on import:

    from rhosocial.user.rbac import groups   # group inheritance (RBAC1)
    from rhosocial.user.rbac import rebac    # relation tuples (Zanzibar)
    from rhosocial.user.rbac import audits   # permission decision log
"""

from typing import ClassVar, Literal, Optional

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.relation import (
    HasMany, BelongsTo,
    AsyncHasMany, AsyncBelongsTo,
)
from rhosocial.activerecord.relation.cache import CacheConfig
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import (
    IntegerPKMixin, DefaultTimestampMixin, CompositePKMixin,
)
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, TimestampType, VarCharType,
)

from .._ddl import (
    create_table, register_table, pk, not_null, default, composite_pk, unique,
)

_RELATION_CACHE = CacheConfig(enabled=True, ttl=300, max_size=100)


# =========================================================================
# Role / Permission
# =========================================================================

class Role(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """RBAC role (unique name)."""
    @classmethod
    def table_name(cls):
        return "roles"

    id: Optional[int] = None
    name: str
    description: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    # M:N to Permission via the RolePermission join table.
    role_permissions: ClassVar[HasMany["RolePermission"]] = HasMany(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )


class AsyncRole(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async RBAC role."""
    @classmethod
    def table_name(cls):
        return "roles"

    id: Optional[int] = None
    name: str
    description: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    role_permissions: ClassVar[AsyncHasMany["AsyncRolePermission"]] = AsyncHasMany(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )


class Permission(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """RBAC permission (resource + action, optional instance / effect / ABAC).

    ``instance_id`` enables object-level permissions (RBAC2): when set, the
    permission applies to a specific resource instance; when None it is a
    wildcard over (resource, action). ``effect`` enables deny-precedence.
    ``condition`` is an optional ABAC clause ("attr==value" / "attr!=value").
    """
    @classmethod
    def table_name(cls):
        return "permissions"

    id: Optional[int] = None
    name: str
    resource: str
    action: str
    effect: Literal["allow", "deny"] = "allow"
    instance_id: Optional[str] = None
    condition: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    role_permissions: ClassVar[HasMany["RolePermission"]] = HasMany(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )


class AsyncPermission(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async RBAC permission."""
    @classmethod
    def table_name(cls):
        return "permissions"

    id: Optional[int] = None
    name: str
    resource: str
    action: str
    effect: Literal["allow", "deny"] = "allow"
    instance_id: Optional[str] = None
    condition: Optional[str] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    role_permissions: ClassVar[AsyncHasMany["AsyncRolePermission"]] = AsyncHasMany(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )


# =========================================================================
# Join tables — composite PK prevents duplicate assignments
# =========================================================================

class UserRole(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """User <-> Role association (composite PK user_id+role_id)."""
    @classmethod
    def table_name(cls):
        return "user_roles"

    @classmethod
    def primary_key(cls):
        return ("user_id", "role_id")

    user_id: int
    role_id: int

    c: ClassVar[FieldProxy] = FieldProxy()

    role: ClassVar[BelongsTo["Role"]] = BelongsTo(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )


class AsyncUserRole(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async User <-> Role association."""
    @classmethod
    def table_name(cls):
        return "user_roles"

    @classmethod
    def primary_key(cls):
        return ("user_id", "role_id")

    user_id: int
    role_id: int

    c: ClassVar[FieldProxy] = FieldProxy()

    role: ClassVar[AsyncBelongsTo["AsyncRole"]] = AsyncBelongsTo(
        foreign_key="role_id",
        cache_config=_RELATION_CACHE,
    )


class RolePermission(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """Role <-> Permission association (composite PK role_id+permission_id)."""
    @classmethod
    def table_name(cls):
        return "role_permissions"

    @classmethod
    def primary_key(cls):
        return ("role_id", "permission_id")

    role_id: int
    permission_id: int

    c: ClassVar[FieldProxy] = FieldProxy()

    permission: ClassVar[BelongsTo["Permission"]] = BelongsTo(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )


class AsyncRolePermission(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async Role <-> Permission association."""
    @classmethod
    def table_name(cls):
        return "role_permissions"

    @classmethod
    def primary_key(cls):
        return ("role_id", "permission_id")

    role_id: int
    permission_id: int

    c: ClassVar[FieldProxy] = FieldProxy()

    permission: ClassVar[AsyncBelongsTo["AsyncPermission"]] = AsyncBelongsTo(
        foreign_key="permission_id",
        cache_config=_RELATION_CACHE,
    )


# --- DDL ----------------------------------------------------------------------

def _join_table(dialect, table_name: str, left: str, right: str):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, left, IntegerType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, right, IntegerType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[composite_pk(dialect, left, right)])


@register_table("roles", "rbac")
def create_roles_table(dialect, table_name: str = "roles"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "id", IntegerType(dialect),
                         constraints=pk(dialect)),
        ColumnDefinition(dialect, "name", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "description", TextType(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[unique(dialect, "name")])


@register_table("permissions", "rbac")
def create_permissions_table(dialect, table_name: str = "permissions"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "id", IntegerType(dialect),
                         constraints=pk(dialect)),
        ColumnDefinition(dialect, "name", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "resource", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "action", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        # VarChar (not Text) so MySQL accepts the DEFAULT — TEXT columns
        # cannot have defaults on MySQL/MariaDB. "allow"/"deny" fit in 16.
        ColumnDefinition(dialect, "effect", VarCharType(dialect, 16),
                         constraints=[not_null(dialect),
                                      default(dialect, "allow")]),
        ColumnDefinition(dialect, "instance_id", TextType(dialect)),
        ColumnDefinition(dialect, "condition", TextType(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[unique(dialect, "name")])


@register_table("user_roles", "rbac")
def create_user_roles_table(dialect, table_name: str = "user_roles"):
    return _join_table(dialect, table_name, "user_id", "role_id")


@register_table("role_permissions", "rbac")
def create_role_permissions_table(dialect,
                                  table_name: str = "role_permissions"):
    return _join_table(dialect, table_name, "role_id", "permission_id")
