# `rhosocial.user.identity` — users and optional identity attributes

`identity` models users. The core is one table: `users`, one row per user.
Everything else in this package is optional and registers only when its
module is imported.

## Core model

| Model | Table | Fields |
|---|---|---|
| `User` / `AsyncUser` | `users` | `id`, `created_at`, `updated_at` |

A deployment that only needs to tell users apart uses this table alone.

## Example profile (optional)

`rhosocial.user.identity.profile` registers `user_infos` and provides the
helpers:

```python
from rhosocial.user.identity.profile import (
    create_user, find_by_username, find_by_email,
    user_info, update_identity, delete_user,
)

user = create_user("alice", "alice@acme.io", display_name="Alice")
find_by_username("alice")          # -> User | None
find_by_email("alice@acme.io")     # -> User | None
user_info(user).status             # "active"
```

`user_infos` holds `user_id` (PK), `username` (unique), `email` (unique),
`display_name` and `status`. It is an example: define your own model with a
`user_id` primary key and pass it to the helpers with `model=`.

Identity creation is one transaction: a failing profile insert (duplicate
username/email) rolls the `users` row back.

Async twins exist for every helper (`create_user_async`, …).

## Credentials (optional)

`rhosocial.user.identity.password` registers `password_auths` and provides
`set_password` / `check_password`. Hashes are self-describing
(`scrypt$N$r$p$salt$hash`), rotation appends a new active row and deactivates
the previous one.

`rhosocial.user.identity.federation` registers `external_identities`, mapping
`(provider, subject)` to one user, enforced by `UNIQUE(provider, subject)`.

## Entities

```mermaid
erDiagram
    USER ||--o| USER_INFO : profile
    USER ||--o{ PASSWORD_AUTH : keeps_history
    USER ||--o{ EXTERNAL_IDENTITY : links
    USER {
        int id PK
        datetime created_at
        datetime updated_at
    }
    USER_INFO {
        int user_id PK
        string username "unique"
        string email "unique"
        string display_name
        string status
    }
```

## Relations are opt-in

Base models declare no navigation descriptors. Compose them when you want
them:

```python
from rhosocial.user.links import user_with_profile

LinkedUser = user_with_profile()
user = LinkedUser.query().where(LinkedUser.c.id == 1).one()
user.info()          # -> UserInfo
```

## Registry behaviour

| Import | Tables registered |
|---|---|
| `rhosocial.user.identity` | `users` |
| `rhosocial.user.identity.profile` | `user_infos` |
| `rhosocial.user.identity.password` | `password_auths` |
| `rhosocial.user.identity.federation` | `external_identities` |

`create_all(backend)` builds exactly the registered set. `run_migrations(backend)`
targets the library's full schema and imports the optional modules itself.
