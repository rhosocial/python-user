# 示例组织架构

参考应用附带一套可选的演示数据，让管理页面和 RBAC 图在初次查看时不是空的。它**不会自动创建**，建表后显式执行：

```bash
rar-user sample seed
```

命令是幂等的：已存在的用户、组、成员关系、角色分配和关系元组都会保留。它也会先种入默认角色，因此全新数据库执行
`rar-user init --skip-existing` 后再执行 `sample seed` 即可。

## 群组

```mermaid
flowchart TD
    platform[platform] --> engineering[engineering]
    engineering --> contractors[contractors]
    identity[identity]
    support[support]
    finance[finance]
    security[security]
```

| 群组 | 继承角色 | 用途 |
|---|---|---|
| `platform` | `user` | 平台运维；其负责人单独持有 `group_admin` |
| `engineering` | `user` | 工程师，挂在 platform 下 |
| `contractors` | `user` | 外部人员，挂在 engineering 下 |
| `identity` | `identity_admin` | 身份管理员 |
| `support` | `user` | 支持团队；其负责人单独持有 `group_admin` |
| `finance` | `user` | 财务操作员 |
| `security` | `auditor` | 只读安全审计 |

## 人员

| 用户 | 角色 | 群组 | 演示什么 |
|---|---|---|---|
| `root` | `super_admin` | — | 全局通配 |
| `identity.admin` | `identity_admin` | `identity` | 领域管理员，角色来自组 |
| `platform.lead` | `group_admin` | `platform` | 有作用域的组管理员 |
| `support.lead` | `group_admin` | `support` | 有作用域的组管理员 |
| `support.agent` | — | `support` | 角色从组继承 |
| `finance.operator` | — | `finance` | 角色从组继承 |
| `security.auditor` | `auditor` | `security` | 只读审计员 |
| `alice` | — | `engineering` | 普通用户 |
| `bob` | — | `engineering` | 普通用户 |
| `contractor` | — | `contractors` | 嵌套组继承 |

## 已登记的联系方式与社交账号

每个示例用户在 `app_user_contacts` 中有手机号；其中五个已验证，`support.agent` 故意保留未验证号码。`root` 与 `alice` 在 `app_user_sensitive` 中还登记了身份证号与住址，账号页只显示掩码。`app_user_social_accounts` 登记了四个社交账号（GitHub、微信、Microsoft、Google），它们只是未来绑定的登记信息，绝不用于登录。

## 领域管理员为什么是两行

`group_admin` 是能力，不是作用域。示例把角色授予负责人，并为每个组加一条关系元组：

```text
group:<platform-id>#admin@user:<platform-lead-id>
group:<support-id>#admin@user:<support-lead-id>
```

判定点要同时检查两者：角色回答“能做什么”，元组回答“对哪个组”。所以 `platform.lead` 能管理 `platform`，不能管理 `support`。

## 登录方式

使用随包交付的 `local` 身份系统时，示例用户用本地口令登录
（`rar-user user set-password`），会话就是 `user_sessions` 里的行，不需要任何外部服务。

如果部署选择 `agentplane` 身份系统，凭据、MFA 和会话由 Keycloak 负责。示例用户仍是本地身份，
所以要先把 provider subject 绑定进来：

```bash
rar-user user link --id <本地用户 id> --provider keycloak --subject <sub>
```

这条显式绑定是安全路径；提供方已验证的邮箱是唯一的自动复用依据。
