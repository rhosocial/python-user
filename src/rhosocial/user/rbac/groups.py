# src/rhosocial/user/rbac/groups.py
"""Optional RBAC module: groups with inheritance (RBAC1).

Adopt-by-import:

    from rhosocial.user.rbac import groups

Registering this module adds ``groups`` / ``user_groups`` / ``group_roles``.
A group inherits the roles of all its ancestors (``parent_id`` chain), so a
user in a child group acquires the roles attached to its parent groups.
"""

from typing import ClassVar, Optional

from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.activerecord.relation import (
    HasMany, BelongsTo,
    AsyncHasMany, AsyncBelongsTo,
)
from rhosocial.activerecord.relation.cache import CacheConfig
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TimestampType, VarCharType,
)
from rhosocial.activerecord.field import (
    IntegerPKMixin, DefaultTimestampMixin, CompositePKMixin,
)

from .._ddl import (
    create_table, register_table, pk, not_null, composite_pk, unique,
)

_CACHE = CacheConfig(enabled=True, ttl=300, max_size=100)


class Group(IntegerPKMixin, DefaultTimestampMixin, ActiveRecord):
    """Group with inheritance support via parent_id (self-reference)."""
    @classmethod
    def table_name(cls):
        return "groups"

    id: Optional[int] = None
    name: str
    parent_id: Optional[int] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    parent: ClassVar[BelongsTo["Group"]] = BelongsTo(
        foreign_key="parent_id", cache_config=_CACHE)
    children: ClassVar[HasMany["Group"]] = HasMany(
        foreign_key="parent_id", cache_config=_CACHE)
    group_roles: ClassVar[HasMany["GroupRole"]] = HasMany(
        foreign_key="group_id", cache_config=_CACHE)


class AsyncGroup(IntegerPKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async group with inheritance."""
    @classmethod
    def table_name(cls):
        return "groups"

    id: Optional[int] = None
    name: str
    parent_id: Optional[int] = None

    c: ClassVar[FieldProxy] = FieldProxy()

    parent: ClassVar[AsyncBelongsTo["AsyncGroup"]] = AsyncBelongsTo(
        foreign_key="parent_id", cache_config=_CACHE)
    children: ClassVar[AsyncHasMany["AsyncGroup"]] = AsyncHasMany(
        foreign_key="parent_id", cache_config=_CACHE)
    group_roles: ClassVar[AsyncHasMany["AsyncGroupRole"]] = AsyncHasMany(
        foreign_key="group_id", cache_config=_CACHE)


class UserGroup(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """User <-> Group association (composite PK user_id+group_id)."""
    @classmethod
    def table_name(cls):
        return "user_groups"

    @classmethod
    def primary_key(cls):
        return ("user_id", "group_id")

    user_id: int
    group_id: int

    c: ClassVar[FieldProxy] = FieldProxy()

    group: ClassVar[BelongsTo["Group"]] = BelongsTo(
        foreign_key="group_id", cache_config=_CACHE)


class AsyncUserGroup(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async User <-> Group association."""
    @classmethod
    def table_name(cls):
        return "user_groups"

    @classmethod
    def primary_key(cls):
        return ("user_id", "group_id")

    user_id: int
    group_id: int

    c: ClassVar[FieldProxy] = FieldProxy()

    group: ClassVar[AsyncBelongsTo["AsyncGroup"]] = AsyncBelongsTo(
        foreign_key="group_id", cache_config=_CACHE)


class GroupRole(CompositePKMixin, DefaultTimestampMixin, ActiveRecord):
    """Group <-> Role association (composite PK group_id+role_id)."""
    @classmethod
    def table_name(cls):
        return "group_roles"

    @classmethod
    def primary_key(cls):
        return ("group_id", "role_id")

    group_id: int
    role_id: int

    c: ClassVar[FieldProxy] = FieldProxy()


class AsyncGroupRole(CompositePKMixin, DefaultTimestampMixin, AsyncActiveRecord):
    """Async Group <-> Role association."""
    @classmethod
    def table_name(cls):
        return "group_roles"

    @classmethod
    def primary_key(cls):
        return ("group_id", "role_id")

    group_id: int
    role_id: int

    c: ClassVar[FieldProxy] = FieldProxy()


def _join_table(dialect, table_name: str, left: str, right: str):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, left, IntegerType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, right, IntegerType(dialect),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[composite_pk(dialect, left, right)])


@register_table("groups", "rbac")
def create_groups_table(dialect, table_name: str = "groups"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "id", IntegerType(dialect),
                         constraints=pk(dialect)),
        ColumnDefinition(dialect, "name", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "parent_id", IntegerType(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[unique(dialect, "name")])


@register_table("user_groups", "rbac")
def create_user_groups_table(dialect, table_name: str = "user_groups"):
    return _join_table(dialect, table_name, "user_id", "group_id")


@register_table("group_roles", "rbac")
def create_group_roles_table(dialect, table_name: str = "group_roles"):
    return _join_table(dialect, table_name, "group_id", "role_id")
