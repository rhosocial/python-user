# 策略导入导出

`rbac.policy` 把 RBAC 状态序列化成 Casbin 形状的字典，并可恢复到在线后端。
适合初始化环境、对比环境差异、或在部署之间迁移角色。

身份系统自身的起始策略在 `rbac.defaults`：一份策略字典加
`seed_default_rbac(backend)`，后者就是拿这份字典调用 `import_policy`。

```python
from rhosocial.user.rbac import export_policy, import_policy

blob = export_policy(backend)
# ... 存成 JSON ...
import_policy(backend, blob, create_missing_users=True)
```

## 结构

```json
{
  "roles": [{"id": 1, "name": "admin"}],
  "permissions": [
    {"id": 1, "name": "read_doc", "resource": "doc", "action": "read",
     "effect": "allow"}
  ],
  "role_permissions": [{"role": "admin", "permission": "read_doc"}],
  "user_roles": [{"user": "alice", "role": "admin"}],
  "groups": [{"id": 1, "name": "staff", "parent_id": null}],
  "user_groups": [{"user": "alice", "group": "staff"}],
  "group_roles": [{"group": "staff", "role": "admin"}],
  "relation_tuples": ["doc:42#viewer@user:7"]
}
```

- `groups`、`user_groups`、`group_roles`、`relation_tuples` 只在对应可选模块
  注册时出现。
- `user_roles` 在 `user_infos` 注册时使用用户名；否则使用字符串化的用户 id。

## 导入语义

- 角色按 `name` 匹配，缺失则创建。
- 权限按 `name` 匹配，缺失则创建（带 `resource`、`action`、`effect`，
  以及可选 `instance_id`/`condition`）。
- `role_permissions` / `user_roles` 幂等：已存在的关联会跳过。
- `user_roles` 引用的用户**不会**被创建，除非
  `create_missing_users=True` 且信息表模块已注册；其邮箱为
  `<username>@imported.local`。
- 关系元组从 `object:type#relation@subject:type` 字符串解析；
  格式错误的条目会被跳过。

返回值是创建计数：

```python
{"roles": 1, "permissions": 1, "users": 1,
 "role_permissions": 1, "user_roles": 1,
 "groups": 0, "user_groups": 0, "group_roles": 0,
 "relation_tuples": 1}
```
