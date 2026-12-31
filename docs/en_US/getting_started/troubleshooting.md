# Troubleshooting

## `DatabaseError: No backend configured`

A model was used before it received a backend. Configure one model and share
the instance:

```python
User.configure(cfg, BackendClass)
backend = User.backend()
UserInfo.__backend__ = backend     # and every other model you query
```

The CLI does this for the models it manages; a library user must do it for
every model class used in the process.

## Duplicate username or email raises an integrity error

That is the design: `username` and `email` are `UNIQUE` in `user_infos`, and
`create_user()` runs both inserts in one transaction, so a conflict leaves
nothing behind. Catch `IntegrityError` from
`rhosocial.activerecord.backend.errors` and turn it into your API's
"username taken" response.

If you replace the profile table, keep those `UNIQUE` constraints — the
database is the only thing that prevents two concurrent inserts from taking
the same username or email.

## `user_infos` table is missing

`user_infos` appears only when `rhosocial.user.models.identity.profile` is imported
(the reference application re-exports it from `rhosocial.user_app.profile`).
If you imported only `rhosocial.user.identity`, only `users` exists.
Call `create_all()` after importing the modules you use.

## An optional table is missing (`groups`, `relation_tuples`, …)

Optional modules register on import. Import them before `create_all()`:

```python
from rhosocial.user.models.rbac import groups, rebac, audits
from rhosocial.user import audit
```

## `checker.can(...)` returns `False` right after assigning a role

The checker caches decisions for `ttl_seconds` (60 by default). Call
`checker.invalidate(user_id)` after role or permission mutations, or create
the checker with a shorter TTL.

## `RuntimeError: relation tuples are not available`

ReBAC was used without importing `rhosocial.user.models.rbac.rebac` (or its models
are not bound to a backend). Import the module and assign
`RelationTuple.__backend__`.

## CLI: `FQN ... required`

The CLI needs a backend or a named connection:

```bash
export RHOSOCIAL_USER_CONNECTION=myapp.connections.prod_db
```

PostgreSQL needs `--connection` (the CLI will not invent host credentials);
`RHOSOCIAL_USER_BACKEND` alone only reaches the built-in SQLite in-memory fallback.
