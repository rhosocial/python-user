# `rhosocial.user.models.identity` — the identity anchor

`identity` models users. The core is one table: `users`, one row per user.
Everything else in this package is optional and registers only when its
module is imported. The `rhosocial.user.identity` package keeps the domain
facade (`from rhosocial.user.identity import User`), the session codec and the
mountable login surface.

## Core model

| Model | Table | Fields |
|---|---|---|
| `User` / `AsyncUser` | `users` | `id`, `created_at`, `updated_at`, `session_epoch` |

A deployment that only needs to tell users apart uses this table alone. The
anchor carries no name, email, password, locale or relationship descriptors:
those belong to the application (or to the optional profile below).

`session_epoch` is the revocation counter of a stateless session: a signed
cookie carries the epoch it was issued under, and every verification re-reads
the row. A password change or a deactivation bumps it.

## Profile (optional)

`rhosocial.user.models.identity.profile` registers `user_infos`: `user_id` (primary
key, foreign key to `users.id` with `CASCADE`), unique `username` and `email`,
`display_name` and `status` (`active` / `disabled`, indexed). The status is
what the local session and token verifiers read, so a disabled account refuses
every outstanding credential at once. It also ships the `create_user` /
`find_by_username` / `update_identity` / `delete_user` helpers and their async
twins.

## Credentials (optional)

`rhosocial.user.models.identity.password` registers `password_auths` and provides
`set_password` / `check_password`. Hashes are self-describing
(`scrypt$N$r$p$salt$hash`), rotation appends a new active row and deactivates
the previous one.

`rhosocial.user.models.identity.federation` registers `external_identities`, mapping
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
        int session_epoch
    }
```

## Attaching application data

Application tables key on `user_id` and own their own lifecycle. A profile,
preferences, memberships and similar rows are application models, not part of
this package. Derive the identity model and mix in the relations the
application needs; the base model stays free of navigation descriptors.

## Registry behaviour

| Import | Tables registered |
|---|---|
| `rhosocial.user.identity` | `users` |
| `rhosocial.user.models.identity.profile` | `user_infos` |
| `rhosocial.user.models.identity.password` | `password_auths` |
| `rhosocial.user.models.identity.federation` | `external_identities` |

`create_all(backend)` builds exactly the registered set. `run_migrations(backend)`
targets the framework's full schema and imports the optional modules itself;
application tables are added by the application's own migration group.
