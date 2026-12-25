# Keycloak 联调标准操作手册

本手册把参考应用接到示例组织架构，并完成一次真实的 Keycloak 登录验收。面向本地开发；生产部署还需 TLS、密钥管理和变更审批。

占位符：`<local-host>` 是应用与 Keycloak 共用的主机名，`<app-port>` 与 `<auth-port>` 是各自端口，`<local-db-scenario>` 是指向开发 PostgreSQL 的命名连接。

## 1. 准备数据库

固定使用开发库，不要另建一套：

```powershell
$env:PYTHONPATH='src;tests'
$env:RHOSOCIAL_USER_CONNECTION='<local-db-scenario>'
$env:RHOSOCIAL_USER_BACKEND='rhosocial.activerecord.backend.impl.postgres'

rar-user init --skip-existing
rar-user sample seed
```

`init` 创建全部已注册表（含 `user_infos`、`app_user_preferences`）并种入默认角色。`sample seed` 幂等；再执行一次，所有计数必须为 0。

示例规模：10 个用户、7 个群组、9 条成员关系、2 条关系元组。

## 2. 准备 Keycloak

Realm 为 `rhosocial`，应用使用**公共**客户端 `user_app`，标准流 + PKCE：

| 配置 | 值 |
|---|---|
| Client authentication | 关闭（公共客户端） |
| Standard flow | 开启 |
| Direct access grants | 关闭 |
| Valid redirect URI | `http://<local-host>:<app-port>/auth/callback` |
| Web origins | `http://<local-host>:<app-port>` |
| Scopes | `openid profile email` |

`email` scope 必须输出 `email` 与 `email_verified`。应用只信任 `email_verified=true`，绝不根据地址本身推断已验证。

手机号登录遵循同一规则：启用能输出 `phone_number` 与 `phone_number_verified` 的 `phone` client scope 后，首次登录才可按 `app_user_contacts` 的已验证手机号匹配。没有该 scope 时，手机号只是已登记联系方式；当前开发 realm 未提供 `phone` scope，因此在那里仍以邮箱作为自动标识。

浏览器会话用 access token 访问兄弟资源服务。本 realm 中它只有 300 秒；
`/auth/continue?next=<url>` 会用保存的 refresh token 续期后回到受信主机目标页。
Tracker 的 `RHOSOCIAL_GHAT_LOGIN_URL` 应指向该入口。

禁用/启用账户时，配置一个具备 `manage-users` 权限的 Keycloak 机密服务账号，
并设置 `RHOSOCIAL_USER_KEYCLOAK_ADMIN_*`。应用会先设置 Keycloak `enabled` 并撤销该用户会话，
再修改本地状态；Keycloak 拒绝时本地变更失败。创建一个启用 service account 的机密客户端
（如 `user-app-admin`），并给它分配 realm-management 的 `manage-users` 与 `view-users` 角色。仅靠本地 `status=disabled`
无法撤销已经签发的 access token。

主机名必须一致。Cookie 按主机隔离；从 `localhost` 打开却被重定向到别的主机名，会丢失 OIDC 流程 cookie，得到 `auth.state_invalid`。

## 3. 启动应用

```powershell
$env:PYTHONPATH='src;tests'
$env:RHOSOCIAL_USER_CONNECTION='<local-db-scenario>'
$env:RHOSOCIAL_USER_OIDC_ISSUER='http://<local-host>:<auth-port>/realms/rhosocial'
$env:RHOSOCIAL_USER_OIDC_CLIENT_ID='user_app'
$env:RHOSOCIAL_USER_OIDC_REDIRECT_URI='http://<local-host>:<app-port>/auth/callback'
$env:RHOSOCIAL_USER_SESSION_SECRET='<至少 32 字节随机值>'
$env:RHOSOCIAL_USER_SESSION_SECURE='false'          # 仅本地 HTTP
$env:RHOSOCIAL_USER_PUBLIC_URL='http://<local-host>:<app-port>'
$env:RHOSOCIAL_USER_STATIC_BEARER='<operator token>'
$env:RHOSOCIAL_USER_APP_HOST='::'                   # Windows：同时监听 IPv4/IPv6
$env:RHOSOCIAL_USER_APP_PORT='<app-port>'
python -c "from rhosocial.user_app.web import run; run()"
```

必须用 `rhosocial.user_app.web.run`，不要直接 `uvicorn`：Windows 上异步 PostgreSQL 驱动拒绝默认 Proactor 事件循环，`run` 会安装 Selector 循环。

以上变量名统一为 `<BRAND>_USER_<FIELD>`（`<BRAND>` 取自 `APP_BRAND`，默认 `RHOSOCIAL`）；
无品牌前缀的 `USER_*` 旧名在本次发布仍作为别名接受。

## 4. 创建测试身份

在 Keycloak 管理控制台的 `rhosocial` realm 创建用户，标记邮箱已验证并设置密码（手工验收可用临时密码）：

| Keycloak 用户名 | 邮箱 | 对应本地示例账户 |
|---|---|---|
| `demo.root` | `root@example.io` | `root`（超级管理员） |
| `demo.platform-lead` | `platform.lead@example.io` | `platform.lead`（有作用域管理员） |
| `demo.alice` | `alice@example.io` | `alice`（普通用户） |
| `demo.support-agent` | `support.agent@example.io` | `support.agent`（普通用户） |

首次登录时，应用按已验证邮箱解析本地账户并写入外部身份链接。邮箱不可信时，改用显式绑定：

```bash
rar-user user link --id <本地用户 id> --provider keycloak --subject <sub>
```

**不要**通过未验证邮箱绑定已有账户。

## 5. 验收清单

| 检查 | 预期 |
|---|---|
| 以 `demo.root` 登录 | 概览显示 Keycloak subject 与 `root@example.io` |
| 账号页 | 已关联身份中出现 `keycloak / <sub>` |
| 手机号字段 | 显示示例手机号；只有已验证行显示“已验证” |
| 身份信息 | 身份证号显示掩码；住址只对本人显示 |
| 社交账号 | 示例账号显示为“已登记”，不作为登录链接 |
| 登记社交账号 | 账号页保存成功；未知 provider 返回 400 |
| 以 root 打开 `/admin/users` | 10 个示例用户 |
| 以 root 打开 `/admin/groups` | 7 个群组，含嵌套 `platform → engineering → contractors` |
| 以 `demo.alice` 登录 | 概览正常；`/admin/users` 返回 403 与 `permission.missing` |
| 以 `demo.platform-lead` 登录 | 可管理 platform 范围，不能管理 support |
| 保存偏好 | 存为 `zh_CN`、`Asia/Shanghai`、`CNY`；locale cookie 随之变化 |
| 退出登录 | 进入 signed-out 页；再次登录应显示 Keycloak 表单，而不是自动 SSO |

超级管理员拥有 `*:*`，所以全部可见。领域管理员持有 `group_admin` 加关系元组 `group:<id>#admin@user:<id>`：角色给能力，元组给范围。令牌中的角色永远不作为授权依据——每次请求都重新读取本地 RBAC 图。

## 6. 与 tracker 联调

tracker 的 web 监听器是同一主机上的资源服务器，启动时需要：

```bash
RHOSOCIAL_GHAT_IDENTITY_OAUTH_ISSUER=http://<local-host>:<auth-port>/realms/rhosocial
RHOSOCIAL_GHAT_IDENTITY_OAUTH_AUDIENCE=ghat
RHOSOCIAL_GHAT_LOGIN_URL=http://<local-host>:<app-port>/auth/continue
```

匿名访问 tracker 会被重定向到 `/auth/continue`，并携带 `next` 目标。user-app
续期 `RHOSOCIAL_ACCESS`（或发起登录）后返回 tracker；tracker 再按 `(iss, sub)`
JIT 出自己的 `ghat_users` 行。

capture 控制台要求 `ghat.admin:admin` scope 或 Keycloak realm 角色
`service-admin`。给运维账号分配 `service-admin`；user-app 的本地 RBAC 不会授予
tracker 权限。

如需不等待 access token 过期、立即让 tracker 本地拒绝，执行：

```bash
rhosocial-github-actions-tracker user disable --issuer <iss> --subject <sub>
```

它写入 `ghat_users.disabled_at`；`user enable` 清除。全局账户禁用仍以 Keycloak 为准。

预期：root 能打开 `/admin/capture`，alice 得到 403；tracker 页面停留超过
access token 有效期后会经过 `/auth/continue`，而不是静默变成匿名。

## 7. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `<local-host>` 访问 502，`localhost` 正常 | 应用只监听 IPv4，代理走 IPv6 | 设 `RHOSOCIAL_USER_APP_HOST=::` |
| Keycloak 返回后 `auth.state_invalid` | 起始主机与 redirect URI 不一致 | 从第一次请求起就用同一主机名 |
| 500 `No backend configured` | 应用模型未加入 `ASYNC_MODELS` | 加到 `rhosocial/user_app/bootstrap.py`；偏好模型已有测试守护 |
| 普通用户访问 `/admin/users` 得到 403 | 群组树授予了管理员角色 | 检查 `group_roles` 与 `user_roles`；普通组应只带 `user` |
| Keycloak 询问“Do you want to log out?” | 结束会话时没有 ID token hint | 预期行为；确认后 SSO 会话结束 |
| 退出后立刻又自动登录 | Keycloak SSO 会话仍有效 | 完成 Keycloak 退出确认，再重新登录 |
| SQL 提示 key 列未约束 | 只是诊断警告 | 不影响正确性 |

## 8. 安全与回滚

- 凭据、MFA、会话由 Keycloak 持有；不要为这些账户创建本地密码行。
- 绝不把令牌中的角色当作授权结论；本地 RBAC 是唯一事实来源，撤销立即生效。
- `sample seed` 是开发演示数据，不得对生产执行。
- 重置开发库：恢复备份，或清空 schema 后重新执行 `rar-user init --skip-existing` 与 `rar-user sample seed`。
- realm/client/redirect 改动要写进 realm 配置文件，保证可重放；真实主机名与口令只放本地未跟踪配置。
