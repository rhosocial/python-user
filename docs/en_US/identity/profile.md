# The example profile

`user_infos` is the reference application's profile table, not part of the
framework. It keeps one row per user with:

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
from rhosocial.user_app.profile import create_user, find_by_username

alice = create_user("alice", "alice@acme.io",
                    display_name="Alice", model=AppUserInfo)
find_by_username("alice", model=AppUserInfo)
```

## Replace its table

Declare the columns on your model and pass it as a source; `base.derivation`
builds the table from those declarations, so no builder function is needed:

```python
from typing import Annotated, Optional

from rhosocial.activerecord.base import UseConstraint, UseSqlType
from rhosocial.activerecord.backend.expression import ColumnUniqueConstraint
from rhosocial.activerecord.backend.expression.types import (
    IntegerType, TextType, VarCharType,
)
from rhosocial.user.identity.models import User
from rhosocial.user_app.profile import UserInfo


class AppUserInfo(UserInfo):
    @classmethod
    def table_name(cls):
        return "app_user_infos"

    user_id: Annotated[int, UseSqlType(IntegerType())]
    # unique columns must be bounded VARCHAR, never TEXT
    username: Annotated[
        str,
        UseSqlType(VarCharType(length=128)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    email: Annotated[
        str,
        UseSqlType(VarCharType(length=255)),
        UseConstraint(ColumnUniqueConstraint),
    ]
    phone: Annotated[str, UseSqlType(VarCharType(length=64))]
    display_name: Annotated[Optional[str], UseSqlType(TextType())] = None


create_all(backend, sources=[User, AppUserInfo])
```

`sources` is the exact model set; `UserInfo` is not included, so its table is
not built.

## Why two tables

`users` answers "which user is this"; `user_infos` keeps the attributes. The
split keeps the identity row small and lets a deployment add, remove or replace
the attribute set without touching `users`.
