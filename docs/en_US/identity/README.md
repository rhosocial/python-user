# Identity

`rhosocial.user.identity` provides the user row. The core registers one table;
the rest of this package is optional and registers only when imported.

## Core model

| Model | Table | Fields |
|---|---|---|
| `User` / `AsyncUser` | `users` | `id`, `created_at`, `updated_at` |

A deployment that only needs to tell users apart uses this table alone.

## Optional profile

`user_infos` is the library's optional profile module: a username, an email, a
display name and a status. It registers only when imported; the helpers come
with it:

```python
from rhosocial.user.identity import User
from rhosocial.user.models.identity.profile import (
    UserInfo, create_user, find_by_username, user_info,
)

alice = create_user("alice", "alice@acme.io", display_name="Alice")
find_by_username("alice").id == alice.id
user_info(alice).status
```

`username` and `email` are unique identifiers; `status` is what the local
session and token verifiers read, so `disabled` refuses every existing
credential. The reference application re-exports the same module from
`rhosocial.user_app.profile` for compatibility. See
[The optional profile](profile.md) for the helper list and for replacing the
table with your own model.

## Optional modules

```python
from rhosocial.user.models.identity import password    # password_auths
from rhosocial.user.models.identity import federation  # external_identities
```

- `password_auths` stores versioned scrypt hashes; rotation appends a new
  active row and deactivates the previous one.
- `external_identities` maps `(provider, subject)` to one user, enforced by
  `UNIQUE(provider, subject)`.

Both are described in [Credentials and federation](credentials.md).

## Relations are opt-in

Base models declare no navigation descriptors. Compose them when you want
them:

```python
from rhosocial.user_app.links import user_with_profile
from rhosocial.user.identity import User

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(alice.id)
user.info().username          # "alice"
```

## Sample organisation

The reference application can populate a small organisation on demand:

```bash
rar-user sample seed
```

It creates super administrators, scoped domain administrators, ordinary users,
nested groups and an auditor. See [Sample organisation](sample-organization.md).
