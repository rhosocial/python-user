# CLAUDE.md — python-user (rhosocial-user) 开发说明

## 项目定位

基于 `rhosocial-activerecord` 的**身份 + RBAC 授权库**，以可组合套件形态交付：
基础实体最小化，能力模块按需引入。

- **发行名**: `rhosocial-user`（PyPI），仓库名 `python-user`
- **版本**: 仅定义于 `pyproject.toml`
- **Python**: >= 3.10
- **上游依赖**: `rhosocial-activerecord` git 分支 `release/v1.0.0.dev30`（见 `pyproject.toml`）
- **支持后端**: PostgreSQL（唯一受支持后端；多租户将来用 schema 隔离）

## 命名空间与公共 API

`src/rhosocial/user/` 是 **开放命名空间目录（PEP 420，无 `__init__.py`）**。
没有门面模块——各模块入口即公共 API：

```python
from rhosocial.user.identity import User, UserInfo          # 最小身份 + 示例信息表
from rhosocial.user.identity import password                # 【可选】密码凭证
from rhosocial.user.identity import federation              # 【可选】外部身份
from rhosocial.user.rbac import PermissionChecker, Role      # 授权核心
from rhosocial.user.rbac import groups, rebac, audits        # 【可选】扩展
from rhosocial.user.schema import create_all                 # 注册制 DDL 引擎
from rhosocial.user.links import user_with_profile           # 可选关系工厂
```

## 目录结构

```
src/rhosocial/user/
├── identity/          # User 最小行 + 字段声明
│   ├── models.py      #   User / AsyncUser + 字段声明
│   ├── profile.py     #   【可选】user_infos + helper
│   ├── password.py    #   【可选】密码凭证
│   └── federation.py  #   【可选】外部身份链接
├── rbac/              # 授权核心
│   ├── models.py      #   Role/Permission/UserRole/RolePermission + 字段声明
│   ├── checker.py     #   PermissionChecker / AsyncPermissionChecker
│   ├── policy.py      #   export_policy / import_policy
│   ├── defaults.py    #   默认角色/权限预设与幂等种子
│   ├── groups.py      #   【可选】RBAC1 组继承
│   ├── rebac.py       #   【可选】Zanzibar 关系元组
│   └── audits.py      #   【可选】决策审计
├── audit/             # 【可选】实体变更审计（audit_log + 事件订阅）
├── integration/       # 【可选】目录快照契约、删除墓碑与投影（业务应用侧）
├── cli/               # 全局接口层（组合根，两级命令）
├── events.py          # 叶子事件总线（audit/SIEM/webhook 同源分流）
├── links.py           # 可选关系工厂（跨模块关联的官方姿势）
├── _sources.py        # 模型注册表（schema 聚合的输入）
├── _ddl.py            # 声明 → 后端 DDL 表达式（CREATE/DROP/INDEX/COMMENT）
├── schema.py          # 语句聚合与批量执行（create_all / create_statements）
└── migrations.py      # @migration 函数：版本、依赖、组事务
```

## 设计铁律

1. **运行测试**: `$env:PYTHONPATH='src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q`
   （Linux/macOS 用 `PYTHONPATH=src:tests .venv3.14/bin/python -m pytest tests/ -q`）
2. **行宽 ≤ 100 字符**
3. **sync/async 完全对称**（同名字段/方法，异步加 `Async` 前缀）
4. **直接继承 ActiveRecord/AsyncActiveRecord**
5. **查询一律走表达式系统**，严禁 SQL 字符串拼接
6. **唯一性由数据库约束保证**：`roles.name`、`permissions.name`、
   `user_infos.username/email`、`external_identities(provider,subject)`；
   自建表同样要加唯一约束。
7. **模型与键的约束**: 模型定义不按后端分叉（差异归方言/适配器/连接配置层）；
   参与 UNIQUE/PK 的文本列必须有界（`VarCharType(n)`），不能用 `TextType`
8. **文件头路径注释**: 每个 .py 首行为自身路径注释
9. **分层与依赖方向**：
   - `identity` 零内部依赖；`rbac` → `identity` 允许；任何模块永不 import `cli/`
   - 基础实体**零关系描述符**；跨模块关系一律经 `links.py` 工厂组合
   - 可选模块（profile / password / federation / groups / rebac / audits / audit）
     只在被 import 时注册模型
10. **模块注册制 schema**：模块被 import 时向 `_sources.SOURCES` 注册同步模型；
    `schema.create_statements` 只把已注册模型经 `_ddl` 变成语句
11. **模型只给声明，不给 SQL**：字段级事实用注记（`UseSqlType` / `UseConstraint` /
    `UseIndex` / `UseComment`）写在模型旁；`_ddl.py` 负责语句构造，
    `migrations.py` 负责版本、依赖与组事务，`schema.py` 负责聚合与执行
12. **示例可替换**：`user_infos` 是可选示例模块，应用可用自己的 1:1 模型替代；
    helper 支持 `model=` 参数，不写死

## 默认 RBAC 预设

`rbac/defaults.py` 提供身份系统的起始策略；`rar-user init` 默认幂等种入
（`--no-seed` 只建表），应用也可直接调用 `seed_default_rbac(backend)`。
种子只建角色/权限与链接，**不建用户、不建组**——分配是部署时的显式动作。

| 角色 | 授予 |
|---|---|
| `super_admin` | 通配权限 `*:*` |
| `identity_admin` | 全部 `user.*` 权限（用户、组、角色、审计） |
| `group_admin` | `user.groups:admin` 与只读；具体组作用域要求关系元组 |
| `auditor` | 域内只读，含 `user.audits:read` |
| `user` | `user.self:read` / `user.self:write` |

约束：

- 权限名即 scope（`user.users:read`）；应用使用的 scope 必须全部落在默认权限里。
- `resource` / `action` 为 `"*"` 是通配；deny 优先与实例级覆盖语义不变。
- `group_admin` 只是**能力**；对某个组的管理权还要求
  `group:<id>#admin@user:<id>` 关系元组（`can_via_relation`）。
- 其他应用的"场景管理员"= 组 + 该应用角色（如 `ghat-admins` + `ghat_admin`），
  成员经 RBAC1 继承，不需新增机制。

## 测试数据库配置（只留在本地）

真实连接配置**不入库**。`tests/config/` 已被 `.gitignore` 覆盖，里面放
`postgres_scenarios.yaml`（格式与 `python-activerecord-postgres` 的
`tests/config/postgres_scenarios.yaml` 一致）与可选的 `postgres_root.pem`：

```
tests/config/postgres_scenarios.yaml
```

`tests/connections.py` 在 import 时读取这些文件并注册
`connections.<scenario>` 命名连接；也可用 `USER_SCENARIOS_CONFIG_PATH`
指定单个文件、`USER_SCENARIOS_CONFIG_DIR` 指定目录。
模板见 `tests/config.example.yaml`（只有占位值）。

CI 不需要本地文件，也不用 secret：job 用 GitHub Actions service container
起 PostgreSQL 18，并在测试前把 scenario YAML（`127.0.0.1` + 一次性口令）
`cat` 进 `tests/config/`——与上游 backend 仓库的 workflow 完全同一套做法。

### 已验证的后端

PostgreSQL 是唯一受支持的后端：migration 契约
（`tests/rbac/test_user_migrations.py`，sync+async）与代表性 CRUD 子集
（base / crud / password / federation / links）已在 PostgreSQL 18 上通过。
SQLite `:memory:` 仍是 `tests/rbac` 的零配置默认，仅用于纯逻辑测试，
不是部署后端。

对远端持久库的两条约束：

- 远端持久库在 fixture 开始前必须先 `drop_all`，否则上一轮表残留会让
  migration UP 失败；
- DDL 执行后必须清 introspector 缓存 → `run_migration_group` 统一
  `clear_cache()`。

Windows 异步驱动需要 SelectorEventLoop → `tests/conftest.py` 设置
`event_loop_policy`。


## CLI（rar-user）

`rar-user` 是**应用层**命令（源码在 `rhosocial.user.app.local.cli`）；框架
`rhosocial.user` 不提供 CLI。两级命令 + FQN 契约（`--backend/--connection` >
`USER_BACKEND/` `USER_CONNECTION` 环境变量 > 由连接配置推导后端）：

```
rar-user init --skip-existing    # 幂等建表 + 默认 RBAC 种子（--no-seed 只建表）
rar-user schema show             # 已注册表清单（部署预检）
rar-user user create|list|show|activate|deactivate|set-password
rar-user user link|unlink|identities
rar-user role create|list|assign|revoke|delete
rar-user permission grant|revoke|list
rar-user group delete --id <id>
rar-user break-glass request --user <id> --reason <text>  # request token
rar-user break-glass approve --request <id>               # approve token
rar-user sync flush                              # retry tracker directory outbox
rar-user epoch show                              # shared RBAC version
rar-user integrity                               # rows pointing at a missing row
rar-user directory init|sync                     # project the control plane directory
rar-user sample seed             # 示例组织（超级管理员/领域管理员/普通用户/群组）
rar-user check [--explain] / matrix
```

版本化 schema 走 ActiveRecord CLI（函数 FQN + 组事务 + 版本记录）：

```
rhosocial-activerecord migrate \
  rhosocial.user.migrations:create_identity_tables \
  rhosocial.user.migrations:create_rbac_tables \
  rhosocial.user.migrations:create_audit_tables \
  rhosocial.user.migrations:add_foreign_keys \
  rhosocial.user.app.local.migrations:create_local_app_tables \
  rhosocial.user.app.local.migrations:add_local_app_foreign_keys \
  --backend-class <backend> --config-class <config> --config ... \
  --record-store user-migrations.json
```

CLI 输出去向与返回码：

- 正常结果写 stdout，错误写 stderr；
- `0` 成功，`2` 用法/FQN 错误，`4` 后端不可用，
  `7` 迁移状态冲突（依赖、已应用/未应用、版本归属），`8` 迁移函数执行失败；
- `--dry-run` 输出 `-- <version> <statement>: <SQL>`，不写库；
- `--list` 列版本/依赖，`--plan` 按方向列执行顺序；
- `--output json` 在 stdout 输出单个 JSON 对象（成功、dry-run、list/plan、失败），
  失败时返回码不变；
- sync 迁移可用 `async_variant="module:function"` 声明异步实现；`--async` 与
  `run_migrations_async` 会选异步函数，但版本记录仍以 sync FQN 为准。

程序内已持有配置好的 backend 时用 `rhosocial.user.migrations.run_migrations`/
`run_migrations_async`；这是应用侧的小段过程代码，可传 `record_store` 写版本记录。

## 目录集成：快照契约与投影

`rhosocial.user.integration` 是业务应用与控制面之间的契约层（可选模块）：

- `directory.py`：冻结 DTO（`DirectorySnapshot` / `DirectoryUser` / `DirectoryGroup` /
  `DirectoryMembership` / `PermissionCatalogEntry` / `DirectoryDeletion`），JSON 往返，
  以及 `DirectorySource` 协议（只有异步方法，因为控制面是异步服务）。
- `tombstones.py`：`directory_deletions` 表。删除是唯一无法由行自身描述的变更，
  所以单独记录；`since` 游标只过滤这张表。
- `projection.py`：`app_*` 投影表与 `DirectoryProjector` / `AsyncDirectoryProjector`
  （`sync(snapshot)` 幂等应用，`pull(client, since)` 拉取后应用，`directory_state`
  保存版本）。
- `client.py`：`SnapshotHttpClient` / `AsyncSnapshotHttpClient`，从控制面读取快照。
- `migrations.py`：`v010_directory_deletions`、`v011_app_directory_projection`。

部署命令（读同一套 `USER_*` 连接变量）：

```
rar-user directory init --record-store directory-migrations.json
rar-user directory sync --url https://console.example --token <service token> [--since N]
```

控制面在 `python-agentplane` 的 console（`/internal/directory/v1/snapshot`），
需要 `directory:read` scope；拉取失败时保持上一份投影不变，命令以 4 退出。

## 引用完整性：外键 + 巡检

模型用类属性声明外键，`_ddl` 把它渲染进 `CREATE TABLE`：

```python
class UserRole(...):
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
        "role_id": ("roles", "id", "cascade"),
    }
```

动作取值 `cascade` / `restrict` / `set null` / `no action`；声明形状或取值写错时
`foreign_key_specs()` 在建模阶段就报错，不会让错误约束进 DDL。

选型口径：

| 关系 | 动作 | 理由 |
|---|---|---|
| 连接表（user_roles / role_permissions / user_groups / group_roles） | `cascade` | 授权指向一个不存在的对象不是事实 |
| `groups.parent_id` | `restrict` | 有子组的组必须先换父或清空 |
| `external_identities.user_id` / `password_auths.user_id` | `cascade` | 凭据与身份链接离开账户没有意义 |
| `permission_audits.user_id` / `audit_log.actor_user_id` | `set null` | 审计要活得比账户久 |
| `app_break_glass_requests.user_id` | `restrict` | 恢复记录不允许悄悄失去主体 |
| `relation_tuples.object_id`（多态，字符串） | 无外键 | 由 `rar-user integrity` 巡检 |

`rar-user integrity` 报告所有仍然悬空的引用（含多态的关系元组），发现即返回非零。
它同时是「旧库在外键迁移之前建的表」的兜底：`add_foreign_keys`（框架 v004）与
`add_local_app_foreign_keys`（应用 v009）只补缺失的约束，按引用形状比对，不会重复添加。

删除只发生在两处：

1. **数据层**：连接表随父行级联，父组被 `restrict` 挡住——即使应用代码写错也不会留下悬空授权；
2. **应用层**：`delete_role` / `delete_group` 是唯一对外的删除路径，负责 `super_admin` 保护、子组拒绝、审计与 epoch bump。

用户经 Web / REST / MCP / CLI 只能走到第 2 层，接口里没有「直接删一行」的入口；模型层的
`delete()` 保持原样，不覆写、不拦截。

## 应用形态（rhosocial.user.app）

一个发行包 `rhosocial-user` 同时包含框架 `rhosocial.user.*` 与自包含的本地身份应用
`rhosocial.user.app.local`；Keycloak 版应用 `rhosocial.user.app.agentplane` 留在仓库里，
但**不进 wheel**（`[tool.setuptools.packages.find] exclude`）。

### 两个内建身份系统

身份系统在部署时选定一次，之后不可切换；令牌接入永远挂在所选系统上，不会出现第二套用户体系。

- `local`：自包含。账号、口令、会话、访问令牌、登录限流、可选的 RBAC 与前端
  （登录/退出、会话管理、账户自助、step-up、管理页）都在本仓库，只依赖
  `rhosocial.user` 的公开 API 与 `[local]` extra 的 Web 栈，**不 import
  `rhosocial.agentplane`**。
- `agentplane`：Keycloak/OIDC 适配（`oidc` / `keycloak_admin` / `directory_sync`），
  复用 local 的通用模块与模板基础。

其它身份系统由使用方自研适配器接入；`USER_IDENTITY_SYSTEM` 必须是已注册的名字，
且不能由请求头或参数逐请求切换。

### 分发与安装

- 单一发行包：`pip install -e ".[local]"` 得到框架 + 本地应用 + Web 栈。
- 入口：`rar-user = rhosocial.user.app.local.cli:main`。
- 模板、静态资源与六种语言的 `.po` 作为 package-data 随包分发。
- `requires-python = ">=3.10"`。
- agentplane 应用需要 `rhosocial-agentplane`，它不是本发行包的依赖。

### 认证、会话与令牌（local）

- 口令凭证在 `password_auths`（框架 `rhosocial.user.identity.password`）。
- `user_sessions`：只存令牌与 CSRF 的 SHA-256 摘要、过期、撤销、step-up 截止与最近活动。
- `user_access_tokens`：个人访问令牌，原文只显示一次，库里存摘要。
- `user_login_throttles`：按归一化标识的摘要计数，窗口 + 锁定。
- 每次解析都检查过期、撤销与账号禁用；失败文案统一，不区分账号是否存在。
- 首个管理员只能由 CLI/初始化流程显式创建：

  ```powershell
  rar-user init --skip-existing --admin-username admin `
      --admin-email admin@example.io --admin-password '<长口令>'
  # 或建表之后
  rar-user admin create --username admin --email admin@example.io
  ```

  没有默认口令，没有隐式登录路径。

### Web

```bash
uvicorn rhosocial.user.app.local.web:from_environment --factory \
    --host 0.0.0.0 --port 8000
```

关键环境变量：`USER_CONNECTION` 或 `USER_SQLITE_PATH` / `USER_DB_*`、
`USER_IDENTITY_SYSTEM`（`local`）、`USER_SESSION_SECURE/COOKIE/TTL_SECONDS`、
`USER_PASSWORD_MIN_LENGTH`、`USER_LOGIN_MAX_FAILURES/WINDOW_SECONDS/LOCKOUT_SECONDS`、
`USER_STEP_UP_TTL_SECONDS`、`USER_LOCALE_MODE/LOCALE/LOCALES_EXTRA`。

### 国际化

- 六种联合国工作语言，`en` 为源语言；目录在
  `src/rhosocial/user/app/local/locales/<code>/LC_MESSAGES/messages.po`。
- 中文统一归一化为 `zh_CN`（不交付繁体目录）；近邻语言用显式映射
  （`pt/gl/ca`→`es`，`uk/be`→`ru`，`fa/ur`→`ar`），其余回落 `en`。
- 阿拉伯语为 RTL；语言切换器在顶栏，六种语言各用自己的语言名。
- `.po` 运行时加载；新增文案后：

  ```powershell
  pybabel extract -F babel.cfg `
      -o src/rhosocial/user/app/local/locales/messages.pot src/rhosocial/user/app/local
  pybabel update -i src/rhosocial/user/app/local/locales/messages.pot `
      -d src/rhosocial/user/app/local/locales -l zh_CN
  ```

### 分层

- `local` 拥有通用应用表（`user_infos`、`app_user_preferences`、`app_user_contacts`、
  `app_user_sensitive`、`app_user_social_accounts`、`app_sync_events`、
  `app_break_glass_requests`、`app_rbac_epoch`）与认证表，以及共享模板、样式与 i18n。
- `agentplane` 拥有 Keycloak/OIDC 相关模块，并从 `local` import 通用 helper。
- 框架 core 永不 import `app.*`。

## 容器镜像

`Dockerfile` 需要三个兄弟仓库作为命名构建上下文，因为它们都不在包索引上，且 core 的
最新线 `feature/backend-suggestions` 尚未合入 release；它需要配套的
`feature/activerecord-migration` 后端（release/dev17 仍在导入旧的 `TableNameMixin`）。

```powershell
$env:AGENTPLANE_CONTEXT = "..\python-agentplane"
$env:ACTIVERECORD_CONTEXT = "..\python-activerecord"
$env:ACTIVERECORD_POSTGRES_CONTEXT = "..\python-activerecord-postgres"
docker buildx bake --load

# 不用 bake 时
docker build --build-context agentplane=..\python-agentplane `
  --build-context activerecord=..\python-activerecord `
  --build-context activerecord-postgres=..\python-activerecord-postgres `
  -t user-app:local .
```

`images.yml` 手动发布 `vistart/user-app:latest` 与阿里云镜像；三个 `*_ref` 输入决定
把兄弟仓库的哪个分支打进镜像。`.dockerignore` 把 `agentplane/` 与 `siblings/` 排除出
主上下文，命名上下文仍然可用。

## 快速参考

| 操作 | 命令 |
|------|------|
| 测试 | `$env:PYTHONPATH='src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q` |
| lint | `.\.venv3.14\Scripts\ruff.exe check src/ tests/` |
| 构建（仅库） | `.\.venv3.14\Scripts\python.exe -m build` |

> 后端包 FQN 约定（activerecord ≥ 1.0.0.dev30）：`USER_TEST_BACKEND` 直接写后端包根
> （如 `rhosocial.activerecord.backend.impl.postgres`），类从 `<fqn>.backend` 解析、
> 连接配置从 `<fqn>.config` 解析。`impl.<backend>` 本身是 PEP 420 开放包，不导出任何类。

## 相关仓库

- `python-activerecord` — ORM 核心（上游）
- `python-activerecord-postgres` — 后端实现（唯一受支持后端）
- `python-activerecord-rbac` — 本项目前身（已转私有归档）
