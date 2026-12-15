# `rhosocial.user.identity` — the identity anchor

`identity` models users. The core is one table: `users`, one row per user.
Everything else in this package is optional and registers only when its
module is imported.

## Core model

| Model | Table | Fields |
|---|---|---|
| `User` / `AsyncUser` | `users` | `id`, `created_at`, `updated_at` |

A deployment that only needs to tell users apart uses this table alone. The
anchor carries no name, email, password, locale or relationship descriptors:
those belong to the application.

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
    USER ||--o{ PASSWORD_AUTH : keeps_history
    USER ||--o{ EXTERNAL_IDENTITY : links
    USER {
        int id PK
        datetime created_at
        datetime updated_at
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
| `rhosocial.user.identity.password` | `password_auths` |
| `rhosocial.user.identity.federation` | `external_identities` |

`create_all(backend)` builds exactly the registered set. `run_migrations(backend)`
targets the framework's full schema and imports the optional modules itself;
application tables are added by the application's own migration group.
