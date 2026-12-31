# The optional profile

`user_infos` is the library's optional profile module
(`rhosocial.user.models.identity.profile`): one row per user with

- `user_id` — primary key, **not** auto-generated, foreign key to
  `users.id` (`CASCADE`) so a profile leaves with its account;
- `username` — `UNIQUE`;
- `email` — `UNIQUE`;
- `display_name`, `status` — optional/with defaults, plus an index on
  `status` (the column the account-state source reads);
- `created_at`, `updated_at`.

It is optional because importing it is the opt-in: no deployment gets the table
unless it (or the reference application, which re-exports it) imports the
module. The reference application's `rhosocial.user_app.profile` is a compatibility
facade over the same table and helpers, so either import path reaches one
definition.

The status is what disables an account: `rhosocial.user.identity.session`
reads it on every session and token verification, so `disabled` stops every
outstanding cookie and token immediately.

## The account-state source

`rhosocial.user.identity.session.UserAccountSource` /
`AsyncUserAccountSource` answer "is this account usable right now" by reading
`users.session_epoch` and the profile row. **Profiles are required by
default**: an account with no profile row reports `NO_PROFILE_STATUS`
(`no_profile`), which no verifier accepts, so sign-in, sessions and tokens all
refuse it. A deployment that genuinely keeps no profile row opts out:

```python
from rhosocial.user.models.identity.profile import AsyncUserInfo
from rhosocial.user.identity.session import AsyncUserAccountSource

# Profile required (the default): no row means not active.
accounts = AsyncUserAccountSource(status_model=AsyncUserInfo)

# A row may be absent, e.g. accounts projected in from elsewhere.
accounts = AsyncUserAccountSource(status_model=AsyncUserInfo, require_profile=False)

# No profile table at all: account state lives somewhere else.
accounts = AsyncUserAccountSource(require_profile=False)
```

Leaving `require_profile=True` while naming no `status_model` raises at
construction: there would be no profile row to require.

`status` carries its default into the DDL (`DEFAULT 'active'`), so a raw
`INSERT` or a backfill that omits the column lands in the same state an ORM
write does.

Because the table is part of the identity DDL group, a database created before
this module existed needs one application of it: `rar-user init --skip-existing`
is idempotent and creates anything missing.

## Helpers

```python
from rhosocial.user.models.identity.profile import UserInfo, create_user

alice = create_user("alice", "alice@acme.io", display_name="Alice")
```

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
from rhosocial.user.models.identity.profile import create_user, find_by_username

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
from rhosocial.user.models.identity.models import User
from rhosocial.user.models.identity.profile import UserInfo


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

## What else can live beside the anchor

The anchor stays `id` + timestamps. Everything below belongs to an application
table keyed by `user_id`; the list is a menu, not a schema to copy wholesale.

| Field | Typical shape | Put it in | Note |
|---|---|---|---|
| `username` | bounded `VARCHAR`, unique | profile | login handle; could instead be owned by the IdP |
| `email` | bounded `VARCHAR`, unique | profile | store the verified flag beside it |
| `email_verified` | `BOOLEAN` | profile | never infer it from the address |
| `display_name` | `VARCHAR` / `TEXT` | profile | what the UI shows |
| `avatar_url` | `TEXT` | profile | a URL, not image bytes |
| `phone` | `VARCHAR` | profile | optional contact, not a login identifier by default |
| `status` | `VARCHAR(16)` | profile | `active` / `disabled`; drives sign-in refusal |
| `given_name`, `family_name` | `VARCHAR` | profile | split names where the domain needs them |
| `locale` | BCP 47 tag | preferences | canonical code, not a translated label |
| `timezone` | IANA name | preferences | e.g. `Asia/Shanghai` |
| `currency` | ISO 4217 code | preferences | e.g. `CNY` |
| `theme`, `notifications_*` | enum / boolean | preferences | presentation choices |
| `job_title`, `department`, `employee_no` | `VARCHAR` | organisation profile | may be tenant-scoped and change on transfer |
| `legal_name`, `date_of_birth`, `address`, `national_id` | typed columns or JSON | sensitive profile | separate table with access control, consent and retention rules |
| `last_login_at`, `last_seen_at` | UTC timestamp | activity / audit | derived from sessions or audit events, not profile truth |
| `provider`, `subject` | `VARCHAR` | `external_identities` | `(provider, subject)` is unique |
| password hash | credential format | `password_auths` | not used when an external IdP owns credentials |
| roles, groups, permissions | relation rows | RBAC tables | never columns on the user |

Rules of thumb:

- If it identifies *which* user this is, it may be an identifier on the profile;
  if it only describes the user, keep it out of `users`.
- If it can be null for most users, it is profile data, not an anchor column.
- If it carries privacy or retention obligations, isolate it in its own table so
  access, export and deletion can be reasoned about separately.
- If it is a preference, store the canonical code; translate in the presentation
  layer.
- If it answers "what happened", record it as an audit or activity event, not as
  mutable profile state.

An application may extend the reference profile by adding fields to its own
model:

```python
class AppUserInfo(UserInfo):
    @classmethod
    def table_name(cls):
        return "app_user_infos"

    phone: Annotated[Optional[str], UseSqlType(VarCharType(length=64))] = None
    avatar_url: Annotated[Optional[str], UseSqlType(TextType())] = None
    job_title: Annotated[Optional[str], UseSqlType(VarCharType(length=128))] = None
```

Then attach it to the derived user model as a `HasOne` relation, exactly as the
reference `AppUser.info` does.
