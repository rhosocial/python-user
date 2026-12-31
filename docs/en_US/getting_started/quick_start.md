# Quick Start

A complete, runnable example against PostgreSQL.

```python
from rhosocial.activerecord.backend.impl.postgres.backend import PostgresBackend
from rhosocial.activerecord.backend.impl.postgres.config import (
    PostgresConnectionConfig,
)

from rhosocial.user.models.impl.postgres.schema import create_all
from rhosocial.user.identity import User
from rhosocial.user.models.identity.profile import (
    UserInfo, create_user, find_by_username, user_info,
)
from rhosocial.user.rbac import (
    Role, Permission, UserRole, RolePermission, PermissionChecker,
)

# 1. Configure one model, share the backend with the rest.
cfg = PostgresConnectionConfig(
    host="localhost", port=5432, database="app",
    username="app", password="<password>", sslmode="prefer",
)
User.configure(cfg, PostgresBackend)
backend = User.backend()
for model in (UserInfo, Role, Permission, UserRole, RolePermission):
    model.__backend__ = backend

# 2. Create the registered tables.
create_all(backend)

# 3. Seed a role, a permission and the link between them.
admin = Role(name="admin")
admin.save()
read_doc = Permission(name="read_doc", resource="doc", action="read")
read_doc.save()
RolePermission(role_id=admin.id, permission_id=read_doc.id).save()

# 4. Create a user (identity + profile in one transaction) and assign the role.
alice = create_user("alice", "alice@acme.io")
UserRole(user_id=alice.id, role_id=admin.id).save()

# 5. Decide.
checker = PermissionChecker()
assert checker.can(alice, "read", "doc") is True
assert checker.can(alice, "write", "doc") is False

# 6. Look up and update.
assert find_by_username("alice").id == alice.id
assert user_info(alice).status == "active"
```

## Why two tables for one person?

`users` is the identity row; `user_infos` keeps the attributes. The split
keeps the identity row small and lets you replace the profile with your own
model. See [The optional profile](../identity/profile.md).

## The same flow through the CLI

```bash
export RHOSOCIAL_USER_CONNECTION=myapp.connections.prod_db
rar-user init --skip-existing
rar-user user create --username alice --password secret --email alice@acme.io
rar-user role create --name admin
rar-user role assign --user 1 --role 1
rar-user permission grant --role 1 --resource doc --action read
rar-user check --user 1 --action read --resource doc --explain
```

## Optional modules

Import a module before `create_all` if you need its tables:

```python
from rhosocial.user.models.identity import profile     # user_infos
from rhosocial.user.models.identity import password     # password_auths
from rhosocial.user.models.identity import federation   # external_identities
from rhosocial.user.models.rbac import groups           # groups + inheritance
from rhosocial.user.models.rbac import rebac            # relation_tuples
from rhosocial.user.models.rbac import audits           # permission_audits
from rhosocial.user import audit                 # audit_log
```

## Async

Every helper has an async twin (same name plus `_async`); every checker method
is awaitable on `AsyncPermissionChecker`.

```python
from rhosocial.user.identity import create_user_async
from rhosocial.user.rbac import AsyncPermissionChecker

user = await create_user_async("alice", "alice@acme.io")
checker = AsyncPermissionChecker()
assert await checker.can(user, "read", "doc")
```

Next: [Troubleshooting](troubleshooting.md).
