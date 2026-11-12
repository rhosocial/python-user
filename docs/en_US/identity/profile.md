# The example profile

`user_infos` is an example, not the core. It keeps one row per user with:

- `user_id` — primary key, **not** auto-generated;
- `username` — `UNIQUE`;
- `email` — `UNIQUE`;
- `display_name`, `status` — optional/with defaults;
- `created_at`, `updated_at`.

## Helpers

| Sync | Async | Purpose |
|---|---|---|
| `create_user(username, email, display_name=None, status="active")` | `create_user_async(...)` | insert `users` + `user_infos` in one transaction |
| `find_by_username(name, model=UserInfo)` | `find_by_username_async(...)` | resolve a user by username |
| `find_by_email(email, model=UserInfo)` | `find_by_email_async(...)` | resolve a user by email |
| `user_info(user, model=UserInfo)` | `user_info_async(...)` | read the profile row |
| `update_identity(user, username=..., email=..., display_name=..., status=...)` | `update_identity_async(...)` | update profile attributes |
| `delete_user(user)` | `delete_user_async(...)` | delete the profile row, then the identity row |

Uniqueness violations surface as `IntegrityError` from the backend; the whole
creation is rolled back, so a failed attempt leaves no `users` row.

## Replace it with your own model

Define a model with the same key shape and pass it to the helpers:

```python
from typing import Optional

from rhosocial.activerecord.model import ActiveRecord
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.field import DefaultTimestampMixin


class AppUserInfo(DefaultTimestampMixin, ActiveRecord):
    @classmethod
    def table_name(cls):
        return "app_user_infos"

    @classmethod
    def primary_key(cls):
        return "user_id"

    @classmethod
    def pk_auto_generated(cls):
        return False

    user_id: int
    username: str
    email: str
    phone: str
    display_name: Optional[str] = None

    c = FieldProxy()
```

```python
from rhosocial.user.identity.profile import create_user, find_by_username

alice = create_user("alice", "alice@acme.io",
                    display_name="Alice", model=AppUserInfo)
find_by_username("alice", model=AppUserInfo)
```

## Replace its DDL

Build the table through the same registry and skip the bundled one:

```python
from rhosocial.activerecord.backend.expression import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, TimestampType, VarCharType,
)
from rhosocial.user._ddl import create_table, pk, not_null, unique


def build_app_user_infos(dialect, table_name="app_user_infos"):
    return create_table(dialect, table_name, [
        ColumnDefinition(dialect, "user_id", IntegerType(dialect),
                         constraints=pk(dialect, auto_increment=False)),
        # unique columns must be bounded VARCHAR, never TEXT
        ColumnDefinition(dialect, "username", VarCharType(dialect, 128),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "email", VarCharType(dialect, 255),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "phone", VarCharType(dialect, 64),
                         constraints=[not_null(dialect)]),
        ColumnDefinition(dialect, "display_name", TextType(dialect)),
        ColumnDefinition(dialect, "created_at", TimestampType(dialect)),
        ColumnDefinition(dialect, "updated_at", TimestampType(dialect)),
    ], table_constraints=[
        unique(dialect, "username"),
        unique(dialect, "email"),
    ])


create_all(backend,
           skip=["user_infos"],
           extra_builders={"app_user_infos": build_app_user_infos})
```

## Why two tables

`users` answers "which user is this"; `user_infos` keeps the attributes. The
split keeps the identity row small and lets a deployment add, remove or replace
the attribute set without touching `users`.
