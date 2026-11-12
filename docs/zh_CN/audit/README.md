# 审计日志

`rhosocial.user.audit` 是可选的、只追加的**实体变更**日志，由叶子事件总线喂入。

```python
from rhosocial.user import audit    # adopt-by-import：注册 audit_log
```

import 时会向 `rhosocial.user.events` 订阅写入器。每个带 `entity_type`
（以及可选 `entity_id`、`actor_user_id`、`before`、`after`）的事件都会被持久化。
在 `AuditLog` 绑定后端之前，写入器是空操作，因此发射方可以无条件调用 `emit()`。

## 发射事件

```python
from rhosocial.user.events import emit

emit("user.created", entity_type="user", entity_id=alice.id,
     actor_user_id=None, after={"username": "alice"})
```

- 订阅者异常会被吞掉：遥测永远不能破坏产生它的操作。
- 事件是异步反应，绝不参与授权判定。
- `before` / `after` 会被 JSON 编码：密码与机密绝不能放进去
  （密码模块只记录用户 id 与 `is_active`）。

## 直接写入

```python
from rhosocial.user.audit import AuditLog

row = AuditLog.record(entity_type="user", entity_id=alice.id,
                      action="created", after={"username": "alice"},
                      actor_user_id=None)
row.occurred_at       # UTC 时间戳
```

## 它不是什么

- 它不是**决策**日志。权限授予/拒绝属于 `permission_audits`
  （见 [RBAC 进阶能力](../rbac/features.md)）。
- 它不删除、不压缩行。保留策略由应用决定：定时 `DELETE`，或部署层的分区策略。

异步孪生：`AsyncAuditLog.record(...)`。
