# Credentials and federation

Both modules are optional: import them to register their tables.

```python
from rhosocial.user.models.identity import password    # password_auths
from rhosocial.user.models.identity import federation  # external_identities
```

## Password credentials

`password_auths` stores versioned scrypt hashes:

```text
scrypt$<N>$<r>$<p>$<salt_b64>$<hash_b64>
```

| Function | Purpose |
|---|---|
| `set_password(user, password)` | deactivate the previous active row, insert a new one (one transaction) |
| `check_password(user, password)` | verify against the active credential(s) |
| `hash_secret(password)` / `verify_secret(password, encoded)` | pure primitives, no DB |

```python
from rhosocial.user.models.identity.password import set_password, check_password

set_password(alice, "correct horse battery staple")
check_password(alice, "correct horse battery staple")   # True
check_password(alice, "wrong")                          # False
```

Notes:

- Rotation keeps history: the old row is deactivated, not deleted.
- Algorithm upgrades need no migration — the format is self-describing, so
  you can re-hash row by row.
- "One active credential per user" is enforced by the service in a
  transaction. A partial unique index would be PostgreSQL/SQLite-only, so the
  schema does not rely on one.
- Password **policy** (length, character classes) is application policy. This
  module only hashes, rotates and verifies.

Async twins: `set_password_async`, `check_password_async`.

## External identities

One external account maps to at most one local user, enforced by
`UNIQUE(provider, subject)`.

| Function | Purpose |
|---|---|
| `link_external_identity(user, provider, subject, display_name=None)` | create the link; raises `ValueError` on a duplicate |
| `find_user_by_external_identity(provider, subject)` | resolve the linked user |
| `list_external_identities(user)` | links of one user |
| `unlink_external_identity(user, provider, subject)` | remove matching links |

```python
from rhosocial.user.models.identity.federation import (
    link_external_identity, find_user_by_external_identity,
)

link_external_identity(alice, "github", "alice-gh")
find_user_by_external_identity("github", "alice-gh")     # -> alice
```

Only the link is stored. OAuth redirects, token exchange and provider
verification belong to the application.

Async twins: `link_external_identity_async`,
`find_user_by_external_identity_async`, etc.
