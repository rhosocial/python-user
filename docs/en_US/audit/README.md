# Audit log

`rhosocial.user.audit` is an optional append-only log of **entity changes**,
fed by the leaf event bus.

```python
from rhosocial.user import audit    # adopt-by-import: registers audit_log
```

Importing the module subscribes a writer to `rhosocial.user.events`. Every
event carrying `entity_type` (and optionally `entity_id`, `actor_user_id`,
`before`, `after`) is persisted. Until `AuditLog` is bound to a backend the
writer is a no-op, so emitters can call `emit()` unconditionally.

## Emitting events

```python
from rhosocial.user.events import emit

emit("user.created", entity_type="user", entity_id=alice.id,
     actor_user_id=None, after={"username": "alice"})
```

- Subscriber exceptions are swallowed: telemetry never breaks the operation
  that produced it.
- Events are asynchronous reactions, never part of an authorization decision.
- `before` / `after` are JSON-encoded: passwords and secrets must never be
  put there (the password module only records the user id and `is_active`).

## Direct writes

```python
from rhosocial.user.audit import AuditLog

row = AuditLog.record(entity_type="user", entity_id=alice.id,
                      action="created", after={"username": "alice"},
                      actor_user_id=None)
row.occurred_at       # UTC timestamp
```

## What the audit log is not

- It is not a **decision** log. Permission grants/denials belong in
  `permission_audits` (see [RBAC advanced features](../rbac/features.md)).
- It does not delete or compact rows. Retention is an application decision:
  either a scheduled `DELETE` or a deployment-level partition strategy.

Async twin: `AsyncAuditLog.record(...)`.
