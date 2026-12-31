# Secondary Development Guide

The current ActiveRecord partition (`identity` / `rbac` / `audit`, each with
minimal base entities plus opt-in capability modules) is a stable design
boundary. Secondary development should **work within those boundaries** rather
than reorganising entities, copying source, or building a parallel stack in the
application package.

> **Golden rule: extend by composition, registration and hooks — not by editing
> upstream code.** If a requirement seems to need a change under
> `src/rhosocial/user/`, first check whether subclassing, the `model=` hook,
> the `sources` argument, event subscription, or a relation factory can do it.

## The rules at a glance

1. Keep application code in your own package; never edit the library source.
2. `identity` has zero internal dependencies; `rbac` may depend on `identity`;
   no business module imports `cli/`.
3. Models subclass ActiveRecord / AsyncActiveRecord directly; declare DDL facts
   next to fields, never SQL strings.
4. Text key/unique columns must use bounded `VarCharType(n)`; uniqueness is
   enforced by database constraints.
5. Always query through the expression system; no SQL string concatenation.
6. sync/async are symmetric: same fields and methods, async names prefixed
   with `Async`.
7. Base entities carry no cross-module navigation descriptors; compose those
   with `links.py` factories.
8. Schema creation consumes *registered* models only; DDL facts come from
   declarations, statements come from `base.derivation`.
9. Versioned deployment uses `@migration` functions (version + dependencies +
   group transaction); clear the introspector cache after DDL.
10. Side effects go through the event bus; subscribers fail open and never
    block an authorisation decision.
11. CLI extensions follow the FQN contract and exit-code conventions; lower
    layers never depend on the CLI.
12. Run tests and lint before committing; keep connection config local.

## 1. Package and layering boundaries

`rhosocial.user` is a **PEP 420 open namespace**: there is no facade module, and
importing a module both exposes its API and registers its tables. Name your own
extension package independently (for example `myapp/authz/`) and interact with
the library through its public API:

```python
# myapp/authz/models.py — your own table, your own domain
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.user._sources import register_source

@register_source("myapp")
class AppPermission(ActiveRecord):
    ...

class AsyncAppPermission(AsyncActiveRecord):
    ...
```

Dependency direction is a hard constraint:

| Rule | Meaning |
|---|---|
| `identity` has zero internal deps | core user model knows nothing of RBAC, audit or events |
| `rbac` → `identity` is allowed | the authorisation layer may resolve users |
| no business module imports `cli/` | the CLI is the composition root; never depend on it |
| core modules skip optional ones | `groups` / `rebac` / `audits` register only when imported |

Do not add a "unified facade", a "unified schema module", or per-model DDL
builders — all three break adopt-by-import semantics and replaceability.

## 2. New models and field declarations

Subclass `ActiveRecord` / `AsyncActiveRecord` directly (optionally with mixins)
and put DDL facts in annotations next to the fields:

```python
# myapp/authz/models.py
from typing import ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.base import (
    UseComment, UseConstraint, UseIndex, UseSqlType,
)
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnUniqueConstraint
from rhosocial.activerecord.backend.expression.types import (
    TextType, VarCharType,
)
from rhosocial.activerecord.field import DefaultTimestampMixin
from rhosocial.activerecord.model import ActiveRecord
from rhosocial.user._sources import register_source


@register_source("myapp")
class AppTag(DefaultTimestampMixin, ActiveRecord):
    @classmethod
    def table_name(cls):
        return "app_tags"

    # Text columns in UNIQUE / PK keys must be bounded, not TextType
    code: Annotated[str, UseSqlType(VarCharType(length=64)),
                     UseConstraint(ColumnUniqueConstraint),
                     UseIndex()]
    note: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()
```

Constraint details:

- Uniqueness is a database guarantee (`ColumnUniqueConstraint` /
  `TableUniqueConstraint` or a composite PK) — never just an application-level
  "check then insert".
- Join tables deduplicate via a composite PK (`CompositePKMixin` plus
  `primary_key()` returning a tuple of columns); see `rbac.UserRole`.
- Models contain no `CREATE TABLE` / `ALTER TABLE`; statements are generated
  by `rhosocial.activerecord.base.derivation` from the declarations.
- Always query through the expression system:
  `model.query().where(model.c.code == value).all()`; never build SQL with
  f-strings.
- sync/async symmetry: the async twin shares the name (with an `Async` prefix),
  table and fields. Only the sync model uses `@register_source` — the registry
  is keyed by table name.
- Start every `.py` with a self-path comment; keep lines at or below 100
  characters.

## 3. Replacing the example profile and extending fields

`user_infos` is a reference implementation. Define your own 1:1 model and pass
it through the helpers' `model=` argument rather than editing it:

```python
from rhosocial.user.models.identity.profile import create_user, find_by_username

alice = create_user("alice", "a@x.io", model=AppUserInfo)
find_by_username("alice", model=AppUserInfo)
```

Keep the shape unchanged when replacing it:

- primary key `user_id`, with `pk_auto_generated()` returning `False`;
- keep `UNIQUE` on `username` / `email` (or an equivalent identifier constraint);
- declare extra columns on your own model and control table creation precisely
  with `create_all(backend, sources=[User, AppUserInfo])` — with no `UserInfo`
  in `sources`, `user_infos` is not created.

See [The example profile](../identity/profile.md).

## 4. Cross-module relations are always opt-in

Base entities (`User`, `Role`, etc.) declare no cross-module navigation
descriptors. When you need `user.info()` / `user.user_roles()`, use a factory
from `rhosocial.user.models.links`:

```python
from rhosocial.user.identity import User
from rhosocial.user.models.links import user_with_profile

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(1)
user.info().username
```

Follow the same recipe for your own factories:

1. Build a **subclass** with `type()`; never mutate the original model.
2. Inject both the descriptor and a `ClassVar[...]` annotation into the new
   class namespace — the core metaclass needs it to resolve forward references.
3. Handle sync/async separately with `HasOne/HasMany` versus
   `AsyncHasOne/AsyncHasMany`.
4. Cache generated classes; delay-import optional modules (as the `groups`
   link does).

```python
from typing import ClassVar

from rhosocial.activerecord.relation import HasOne

def user_with_app_tag(base=User):
    from .models import AppTag  # delayed import keeps the module optional

    ns = {
        "__annotations__": {"app_tag": ClassVar[HasOne[AppTag]]},
        "app_tag": HasOne(foreign_key="user_id"),
    }
    return type("Linked" + base.__name__, (base,), ns)
```

Note the distinction: within-domain join-table relations (such as
`UserRole.role`) may keep their descriptors; what is forbidden is writing a
"user ↔ optional-module entity" relation onto a base entity. The framework
never imports `links.py` — relations are purely a consumer choice.

The library declares no foreign keys. Multi-row invariants are enforced in
transactions: use `with backend.transaction():` (sync) or
`async with backend.transaction():` for your own multi-table writes.

## 5. Schema and migrations

Table creation is "register → derive → execute"; do not invent a parallel
process:

```python
from rhosocial.user.models.impl.postgres.schema import (
    create_all, create_statements, registered_domains,
)

registered_domains()                              # {domain: [table, ...]}
create_all(backend, sources=[User, AppUserInfo])  # precise table set
create_statements(backend, sources=[...])         # statements, no execution
```

Migrations must declare a version, dependencies and an async variant;
ordering and transactions come from the group runner:

```python
from rhosocial.activerecord.backend.migration import migration
from rhosocial.user.models.impl.postgres.migration import run_migrations

@migration(
    "v004_app_tables",
    dependencies=("v003_audit_tables",),
    async_variant="myapp.migrations:create_app_tables_async",
)
def create_app_tables(ctx):
    ctx.apply(*create_statements(ctx.backend, sources=[AppTag]))

run_migrations(backend, functions=(create_app_tables,),
               record_store="myapp-migrations.json")
```

Migration rules:

- one version per domain; dependencies point at upstream versions, and the
  group transaction keeps the batch atomic;
- clear the introspection cache after DDL — `run_migration_group` already calls
  `introspector.clear_cache()`; a custom executor must do the same;
- on remote persistent databases, call `drop_all` before test fixtures or
  leftover tables will make an UP migration fail;
- backend differences belong in dialects / adapters / connection config;
  model definitions never fork by backend;
- the version identity is always the sync FQN; `--async` only switches the
  implementation.

## 6. Events and side effects

All identity/RBAC changes are emitted from `rhosocial.user.events`. It is a leaf
module with zero internal dependencies; emitters call it unconditionally and it
is a no-op with no subscribers:

```python
from rhosocial.user import events

unsubscribe = events.subscribe("role.granted", my_handler)
# ...
unsubscribe()
```

- Audit tables, webhooks and SIEM outlets are all **consumers of one stream**;
  do not hard-code consumers into emitters.
- Subscriber exceptions are swallowed (fail-open): telemetry must never break
  the operation that produced it, nor block an authorisation decision path.
- Use `subscribe` / `emit` for sync and `subscribe_async` / `emit_async` for
  async; tests use `clear()` to drop subscriptions.

## 7. CLI extensions

`rar-user` uses two-level commands and an FQN contract:

- backend/connection resolution order: `--backend/--connection` flags, then
  `RHOSOCIAL_USER_BACKEND` / `RHOSOCIAL_USER_CONNECTION` env vars, then inference from connection
  config;
- results go to stdout, errors to stderr; exit codes `0` success, `2`
  usage/bad FQN, `4` backend unavailable, `7` migration state conflict, `8`
  migration function failure;
- `--dry-run` prints `-- <version> <statement>: <SQL>`; `--list` / `--plan`
  show versions, dependencies and order; `--output json` emits one JSON object
  on stdout.

Register new commands under `cli/`, keeping lower layers free of `cli/` imports.

## 8. Tests and pre-commit checklist

```powershell
# Windows
$env:PYTHONPATH='src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q
.\.venv3.14\Scripts\ruff.exe check src/ tests/
```

```bash
# Linux / macOS
PYTHONPATH=src:tests .venv3.14/bin/python -m pytest tests/ -q
.venv3.14/bin/ruff check src/ tests/
```

Checklist:

- [ ] Real connection config lives only in `tests/config/` (gitignored); the
      template keeps placeholder values.
- [ ] Windows async tests need the SelectorEventLoop (`tests/conftest.py`
      already sets the policy).
- [ ] Every new model has a sync/async twin with symmetric fields and methods.
- [ ] New tables are registered, covered by a migration, and visible in
      `registered_domains()`.
- [ ] Unique constraints / bounded key types checked; no SQL string building.
- [ ] Migration and a representative CRUD subset pass on SQLite plus at least
      one remote backend.
- [ ] Docs stay in sync: update both the Chinese and English pages under
      `docs/`.

Next: [Architecture](../introduction/architecture.md).
