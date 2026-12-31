# 进阶能力

三个模块都是可选的：import 才注册表。

```python
from rhosocial.user.models.rbac import groups   # RBAC1 组继承
from rhosocial.user.models.rbac import rebac    # 关系元组
from rhosocial.user.models.rbac import audits   # permission_audits
```

## 默认策略

`rhosocial.user.rbac.defaults` 提供身份系统自身的起始策略。`rar-user init`
默认种入（`--no-seed` 只建表、不种定义）；应用也可以直接调用
`seed_default_rbac(backend)`。种子是幂等的，且**不建用户、不建组**——分配是
部署时的显式动作。

| 角色 | 授予 |
|---|---|
| `super_admin` | 通配权限 `*:*` |
| `identity_admin` | 全部 `user.*` 权限（用户、组、角色、审计） |
| `group_admin` | `user.groups:admin` 与只读权限；具体组的作用域来自 `group:<id>#admin@user:<id>` |
| `auditor` | 域内只读，含 `user.audits:read` |
| `user` | `user.self:read` / `user.self:write` |

权限名就是 scope 字符串（`user.users:read`），token scope 与 RBAC 检查用同一
个词。`resource` 或 `action` 为 `"*"` 表示通配；deny 优先与实例级规则照常生效。

群组管理员需要两半：角色授予**能做什么**，关系元组授予**对哪个组**。

其他应用的"场景管理员"是一个承载该应用角色的组：建 `ghat-admins`、挂
`ghat_admin`、把用户加进组即可，成员经 RBAC1 继承，无需改代码。

## 组继承（RBAC1）

组承载角色；子组中的用户继承所有祖先组挂载的角色。

```python
from rhosocial.user.models.rbac.groups import Group, GroupRole, UserGroup

parent = Group(name="Admins"); parent.save()
child = Group(name="SuperAdmins", parent_id=parent.id); child.save()

GroupRole(group_id=parent.id, role_id=admin.id).save()
UserGroup(user_id=alice.id, group_id=child.id).save()

PermissionChecker().can(alice, "delete", "user")    # True
```

祖先遍历是一次查询后的内存计算；只有模块已注册**且**模型绑定了后端时，
checker 才会考虑组。

`groups.name` 唯一；`groups.parent_id` 是普通整数（无外键），树的一致性由
应用维护。

## ReBAC 关系元组

Zanzibar 风格直连元组：
`<object_type>:<object_id>#relation@<subject_type>:<subject_id>`
（例如 `doc:42#viewer@user:7`）。

```python
checker.grant_relation("doc", "42", "viewer", "user", "7")
checker.can_via_relation("user", "7", "viewer", "doc", "42")   # True
checker.revoke_relation("doc", "42", "viewer", "user", "7")
```

元组用于按对象共享，与角色判定互补；调用点上任一路径通过即可。
未 import 该模块时调用会抛出明确的 `RuntimeError`。

## ABAC 条件

`Permission.condition` 是针对 `resource_attrs` 与用户对象求值的小表达式：

```text
status==draft
owner_id==user.id
dept==sales and level>=5
tier exists
role in [admin, owner]
```

支持运算符：`==`、`!=`、`>`、`>=`、`<`、`<=`、`in`、`not in`、`exists`、
`and`、`or`、括号，以及 `user.<field>` 引用。

解析器是递归下降实现，绝不使用 `eval`；无法解析的条件求值为 `False`
（fail-closed）。

```python
Permission(name="edit_draft", resource="doc", action="edit",
           condition="status==draft")
```

## 持久化决策

`permission_audits` 是只追加的决策日志。把 checker 的 `on_decision` 回调接进去：

```python
from rhosocial.user.models.rbac import audits          # 注册 permission_audits
from rhosocial.user.models.rbac.audits import PermissionAudit
from rhosocial.user.rbac import PermissionChecker


def write_audit(event):
    PermissionAudit(
        user_id=event["user_id"], action=event["action"],
        resource=event["resource"], instance_id=event["instance_id"],
        allowed=event["allowed"], reason=event["reason"],
    ).save()


checker = PermissionChecker(on_decision=write_audit)
```

这个日志记录**决策**；另一个[审计模块](../audit/README.md)记录**实体变更**。

`AsyncPermissionChecker` 的 ReBAC 方法也有异步孪生。
