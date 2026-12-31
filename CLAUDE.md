# CLAUDE.md — python-user (rhosocial-user) 开发说明

## 项目定位

基于 `rhosocial-activerecord` 的**身份 + RBAC 授权库**，以可组合套件形态交付：
基础实体最小化，能力模块按需引入。

- **发行名**: `rhosocial-user`（PyPI），仓库名 `python-user`
- **版本**: 仅定义于 `pyproject.toml`
- **Python**: >= 3.8
- **上游依赖**: `rhosocial-activerecord` git 分支 `release/v1.0.0.dev30`（见 `pyproject.toml`）
- **支持后端**: PostgreSQL（唯一受支持后端；多租户将来用 schema 隔离）

## 命名空间与公共 API

`src/rhosocial/user/` 是 **开放命名空间目录（PEP 420，无 `__init__.py`）**。
没有门面模块——各模块入口即公共 API：

```python
from rhosocial.user.identity import User                    # 最小身份
from rhosocial.user.models.identity import profile          # 【可选】user_infos + helper
from rhosocial.user.models.identity import password         # 【可选】密码凭证
from rhosocial.user.models.identity import federation       # 【可选】外部身份
from rhosocial.user.identity import session                 # 【可选】本地签名会话
from rhosocial.user.models.identity import token            # 【可选】本地不透明令牌
from rhosocial.user.identity import web                     # 【可选】可挂载登录面（[web] extra）
from rhosocial.user.rbac import PermissionChecker, Role      # 授权核心
from rhosocial.user.models.rbac import groups, rebac, audits  # 【可选】扩展
from rhosocial.user.models.impl.postgres.schema import create_all  # 注册制 DDL 引擎
from rhosocial.user.models.links import user_with_roles     # 可选关系工厂
```

**命名约定（家族统一）**：ActiveRecord 定义与其数据逻辑一律在
`src/rhosocial/user/models/`；后端/厂商相关的东西（DDL 命名查询与版本化迁移）
一律在 `src/rhosocial/user/models/impl/<vendor>/`。当前只实现 PostgreSQL，
第二个厂商是**兄弟包**（新建 `models/impl/<vendor>/` 发行包），不在 postgres
目录里按后端分叉。纯契约（会话编解码、登录面、授权引擎、快照 DTO）留在原
`identity/` `rbac/` `audit/` `integration/` 下，它们不 import `rhosocial.activerecord`。

## 目录结构

```
src/rhosocial/user/
├── models/            # 全部 ActiveRecord 定义与其数据逻辑（开放命名空间，无 __init__.py）
│   ├── identity/      # 身份域的表与其操作
│   │   ├── models.py      #   User / AsyncUser + 字段声明
│   │   ├── profile.py     #   【可选】user_infos + helper
│   │   ├── password.py    #   【可选】密码凭证
│   │   ├── federation.py  #   【可选】外部身份链接
│   │   ├── token.py       #   【可选】local_tokens + 不透明令牌签发/校验
│   │   └── deletion.py    #   【可选】删除/擦除流程（墓碑 + 跨域清理）
│   ├── rbac/
│   │   ├── models.py      #   Role/Permission/UserRole/RolePermission + 字段声明
│   │   ├── groups.py      #   【可选】RBAC1 组继承
│   │   ├── rebac.py       #   【可选】Zanzibar 关系元组
│   │   └── audits.py      #   【可选】决策审计
│   ├── audit/
│   │   └── models.py      #   【可选】audit_log（订阅写在 audit/__init__.py）
│   ├── integration/       # 【可选】目录墓碑、投影表与其迁移组
│   │   ├── tombstones.py  #   directory_deletions
│   │   ├── projection.py  #   app_* 投影表 + DirectoryProjector
│   │   └── migrations.py  #   v010/v011：应用侧一组有序迁移
│   ├── links.py           # 可选关系工厂（跨模块关联的官方姿势）
│   └── impl/
│       └── postgres/      # 唯一受支持后端；第二个厂商是兄弟包，不在此目录分叉
│           ├── ddl.py     #   声明 → 该方言的类型化语句（ModelDDL / ForeignKeyCatalog）
│           ├── schema.py  #   命名查询（create_table/create_index/drop_table…）+ 程序内调用者
│           └── migration.py # 有序版本 v001–v004（NamedMigration 类 + @migration 函数）
├── identity/          # 契约层：本地会话与可挂载登录面
│   ├── session.py     #   【可选】HMAC 会话编解码 + 本地会话校验器
│   └── web/           #   【可选】可挂载登录面（FastAPI router + login.html + 6 语言目录）
│       ├── surface.py #     LocalLoginSurface（注入式构造，无部署值默认值）
│       ├── templates.py #   宿主 Jinja 环境的三种来源
│       ├── catalogue.py #   库自带的登录文案（en/zh_CN/ar/fr/ru/es）
│       └── locale.py  #     语言标签 → 六种目录的显式映射
├── rbac/              # 授权引擎层
│   ├── checker.py     #   PermissionChecker / AsyncPermissionChecker
│   ├── policy.py      #   export_policy / import_policy
│   ├── defaults.py    #   默认角色/权限预设与幂等种子
│   ├── condition.py   #   ABAC 条件求值
│   ├── cache.py       #   决策缓存
│   └── fastapi.py     #   【可选】require_permission 依赖
├── audit/             # 【可选】事件订阅：把事件写进 models/audit/models.py 的 audit_log
├── integration/       # 【可选】快照契约（directory.py）与 HTTP 客户端（client.py）
├── cli/               # 全局接口层（组合根，两级命令）
├── events.py          # 叶子事件总线（audit/SIEM/webhook 同源分流）
├── settings.py        # 部署身份（环境变量 → Settings）
└── _sources.py        # 模型注册表（schema 聚合的输入）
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
   - `models/identity` 零内部依赖；`models/rbac` → `models/identity` 允许；
     任何模块永不 import `cli/`；纯契约层（`identity/session.py`、`identity/web/`、
     `rbac/checker.py` 等）可以 import `models/`，反向不行（模型不 import 引擎）
   - 基础实体**零关系描述符**；跨模块关系一律经 `models/links.py` 工厂组合
   - 可选模块（profile / password / federation / token / deletion / groups / rebac /
     audits / audit）只在被 import 时注册模型
10. **模块注册制 schema**：模块被 import 时向 `_sources.SOURCES` 注册同步模型；
    `models/impl/postgres/schema.create_statements` 只把已注册模型经命名查询变成语句
11. **模型只给声明，不给 SQL**：字段级事实用注记（`UseSqlType` / `UseConstraint` /
    `UseIndex` / `UseComment`）写在模型旁；`models/impl/postgres/ddl.py` 把声明翻译成
    **所选后端方言**的类型化语句，`models/impl/postgres/schema.py` 是这些语句的命名查询
    入口兼程序内调用者，`models/impl/postgres/migration.py` 负责版本/依赖/组事务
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

- 权限名即 scope（`user.users:read`）；`user_app` 的 `ALL_SCOPES` 必须全部落在
  默认权限里，由 `tests/user_app/test_guard.py` 守住。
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

`rar-user` 是**应用层**命令（源码在 `rhosocial.user_app.cli`，入口名保留）；框架
`rhosocial.user` 不提供 CLI。两级命令 + FQN 契约（`--backend/--connection` >
`RHOSOCIAL_USER_BACKEND/` `RHOSOCIAL_USER_CONNECTION` 环境变量 > 由连接配置推导后端）：

```
rar-user init --skip-existing    # 幂等建表 + 默认 RBAC 种子（--no-seed 只建表；
                                # --schema <name> 先建 CREATE SCHEMA IF NOT EXISTS 再限定全部表）
rar-user schema show             # 已注册表清单（部署预检）
rar-user user create|list|show|activate|deactivate|set-password
                                # create: --username + --password 一步建立可登录账号；
                                # 登录名即 username；--email 可选（默认 <username>@users.local）
rar-user user link|unlink|identities
rar-user role create|list|assign|revoke|delete
rar-user permission grant|revoke|list
rar-user group delete --id <id>
rar-user break-glass request --user <id> --reason <text>  # request token
rar-user break-glass approve --request <id>               # approve token
rar-user token issue --user <id> --scope a,b [--expires 7d|2027-01-01T00:00:00]
                                                 # opaque token: printed once
rar-user token revoke --id <row> | --token <raw> # mark one token revoked
rar-user token list [--user <id>]                 # rows only, never token values
rar-user sync flush                              # retry tracker directory outbox
rar-user epoch show                              # shared RBAC version
rar-user integrity                               # rows pointing at a missing row
rar-user directory init|sync                     # project the control plane directory
rar-user sample seed             # 示例组织（超级管理员/领域管理员/普通用户/群组）
rar-user check [--explain] / matrix
```

版本化 schema 走后端 CLI 的类迁移（一批一条命令 + 版本记录）；函数式 `@migration`
只在程序内由 `run_migrations` / `run_migrations_async` 执行：

```powershell
python -m rhosocial.activerecord.backend.impl.postgres named-migration `
  rhosocial.user.models.impl.postgres.migration --all `
  --named-connection connections.production --record-store user-migrations.json
```

## schema 的唯一来源：命名查询 + 后端 CLI

**建表定义只写一次**，就是 `rhosocial.user.models.impl.postgres.schema` 里的命名查询。每个函数以
`dialect` 为首参，返回**该后端自己的**类型化 DDL 语句（`CreateTableStatement` /
`CreateIndexStatement` / `CommentOnStatement` / `DropTableStatement`），后端独有语法由各
后端 DDL 负责；`models/impl/postgres/ddl.py` 的 `ModelDDL` 是它们共用的声明→语句翻译
（读 `ModelDDLDeclaration` 访问器，不碰 `model_fields` 细节、不写 SQL 字符串）。

| 命名查询 | 参数 | 产出 |
|---|---|---|
| `rhosocial.user.models.impl.postgres.schema.create_schema` | `schema`、`if_not_exists` | `CREATE SCHEMA IF NOT EXISTS`（无 schema 命名空间的方言拒绝） |
| `rhosocial.user.models.impl.postgres.schema.create_table` | `table`、`if_not_exists`、`schema` | `CREATE TABLE`（方言支持时内联索引与列注释） |
| `rhosocial.user.models.impl.postgres.schema.create_index` | `table`、`index`、`schema` | `CREATE INDEX` |
| `rhosocial.user.models.impl.postgres.schema.comment_on_column` | `table`、`column`、`schema` | `COMMENT ON COLUMN` |
| `rhosocial.user.models.impl.postgres.schema.drop_table` | `table`、`if_exists`、`schema` | `DROP TABLE` |

`schema` 默认 `None`（保持原有输出，由模型/连接默认决定限定）；给定值时同时限定表名与
**每一个被引用的表名**（外键的 `REFERENCES` 跟着走），避免 `search_path` 把表建到别处、
或把外键绑到别的 schema。`SchemaMigration` 也有同名类属性，命名迁移可按 schema 执行。

**schema 命名空间也只有一个入口**：`models/impl/postgres/schema.create_namespace(backend, name)` /
`create_namespace_async`（程序内；与同名命名查询区分：那个渲染语句，这个执行它）与
`create_all(..., schema=…)` / `create_all_async(..., schema=…)`
（连同表一起）都会先应用 `create_schema` 命名查询；`create_statements(..., schema=…)`
返回的语句列表也以它开头。SQLite / Firebird 这类没有 schema 命名空间的方言在**构造语句时**
就抛 `UnsupportedFeatureError`，不会渲染出引擎跑不了的 SQL。应用不再手写
`CREATE SCHEMA IF NOT EXISTS`。

**两条轨道不可互换**：`create_all` / `drop_all` / `create_namespace` / `StatementPlan.apply`
只接受同步后端，异步后端改用带 `_async` 的对应入口；反之亦然。同步入口拿到异步后端会在
执行前抛 `BackendTrackError`（否则协程无人 await，只留下 `RuntimeWarning`，一行也不写）。

**部署/CI 用后端 CLI 执行**（`named-migration` 是能跑 DDL 的那个子命令，SQLite 示例）：

```powershell
# 框架表（identity / rbac / audit + 外键补齐），幂等记录在 --record-store
python -m rhosocial.activerecord.backend.impl.sqlite named-migration `
  rhosocial.user.models.impl.postgres.migration --all `
  --db-file user.sqlite --record-store user-migrations.json

# 应用表（联系人 / outbox / break-glass / epoch + 外键补齐；user_infos 属框架组）
python -m rhosocial.activerecord.backend.impl.sqlite named-migration `
  rhosocial.user_app.ddl.migrations --all `
  --db-file user.sqlite --record-store user-app-migrations.json

# PostgreSQL（唯一受支持的生产后端）：用命名连接，先框架后应用
python -m rhosocial.activerecord.backend.impl.postgres named-migration `
  rhosocial.user.models.impl.postgres.migration --all `
  --named-connection connections.production --record-store user-migrations.json
```

`--dry-run` 逐条打印渲染后的 SQL；`--direction down` 逆序删表；单条迁移用
`rhosocial.user.models.impl.postgres.migration.RbacTables` 这样的**类 FQN**（不是版本号）。
跨模块依赖（如应用表依赖框架 `users`）`--all` 不支持，靠**命令顺序**保证：框架组先行。

**单条定义也可以用 CLI 执行**：共享的 `named-expression` 子命令接受任何实现
`Executable` 的表达式，而 DDL 语句现在声明 `statement_type = DDL`，所以建表/建索引/
删表这类**语句级**定义可以单条执行或 `--dry-run` 预览：

```powershell
python -m rhosocial.activerecord.backend.impl.sqlite named-expression `
  rhosocial.user.models.impl.postgres.schema.create_table --dry-run --param table=users
```

片段（列定义、约束等不是独立语句的节点）仍然只作为命名查询的组成部分，不单独执行。

程序内（测试、`rar-user init`、`@migration` 函数）调用**同一批定义**：
`schema.create_statements(backend)` / `create_all(backend)` 解析上面这些命名查询后执行，
所以 schema 不会出现第二份定义。`user_app` 的 Web 进程**不在启动时建表**，只绑定模型；
部署由上面的 CLI 完成。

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

程序内已持有配置好的 backend 时用 `rhosocial.user.models.impl.postgres.migration.run_migrations`/
`run_migrations_async`；这是应用侧的小段过程代码，可传 `record_store` 写版本记录。

## 目录集成：快照契约与投影

`rhosocial.user.integration` 是业务应用与控制面之间的契约层（可选模块）：

- `directory.py`：冻结 DTO（`DirectorySnapshot` / `DirectoryUser` / `DirectoryGroup` /
  `DirectoryMembership` / `PermissionCatalogEntry` / `DirectoryDeletion`），JSON 往返，
  以及 `DirectorySource` 协议（只有异步方法，因为控制面是异步服务）。
- `models/integration/tombstones.py`：`directory_deletions` 表。删除是唯一无法由行自身描述的变更，
  所以单独记录；`since` 游标只过滤这张表。
- `models/integration/projection.py`：`app_*` 投影表与 `DirectoryProjector` / `AsyncDirectoryProjector`
  （`sync(snapshot)` 幂等应用，`pull(client, since)` 拉取后应用，`directory_state`
  保存版本）。
- `client.py`：`SnapshotHttpClient` / `AsyncSnapshotHttpClient`，从控制面读取快照。
- `models/integration/migrations.py`：`v010_directory_deletions`、`v011_app_directory_projection`。

部署命令（读同一套 `RHOSOCIAL_USER_*` 连接变量）：

```
rar-user directory init --record-store directory-migrations.json
rar-user directory sync --url https://console.example --token <service token> [--since N]
```

控制面在 `python-agentplane` 的 console（`/internal/directory/v1/snapshot`），
需要 `directory:read` scope；拉取失败时保持上一份投影不变，命令以 4 退出。

## 引用完整性：外键 + 巡检

模型用类属性声明外键，`models/impl/postgres/ddl.py` 把它渲染进 `CREATE TABLE`：

```python
class UserRole(...):
    __foreign_keys__ = {
        "user_id": ("users", "id", "cascade"),
        "role_id": ("roles", "id", "cascade"),
    }
```

动作取值 `cascade` / `restrict` / `set null` / `no action`；声明形状或取值写错时
`ForeignKeyCatalog.specs()` 在建模阶段就报错，不会让错误约束进 DDL。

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
`add_user_app_foreign_keys`（应用 v009）只补缺失的约束，按引用形状比对，不会重复添加。

删除只发生在两处：

1. **数据层**：连接表随父行级联，父组被 `restrict` 挡住——即使应用代码写错也不会留下悬空授权；
2. **应用层**：`delete_role` / `delete_group` 是唯一对外的删除路径，负责 `super_admin` 保护、子组拒绝、审计与 epoch bump。

用户经 Web / REST / MCP / CLI 只能走到第 2 层，接口里没有「直接删一行」的入口；模型层的
`delete()` 保持原样，不覆写、不拦截。

## 默认应用（rhosocial.user_app）

`user_app` 是库的默认应用形态，不属于库的零协议红线。

### 分发形态：同仓第二个发行包，不发布

发布到包索引的只有 `rhosocial-user`（内容仅 `rhosocial.user`）。应用是同一个仓库里的
**第二个发行包** `rhosocial-user-app`，源码在 `apps/user_app/src/rhosocial/user_app/`，
**不发布**——它不进 `rhosocial-user` 的 wheel，也不单独上传索引：

```powershell
# 开发/部署都从仓库路径安装（仓库根目录执行；worktree 同理）
uv pip install --python .venv3.15 -e . -e apps/user_app
```

- 库的 `pyproject.toml` 没有 `rar-user` 入口、没有 `app` extra、也没有
  `rhosocial.user_app` 的 package-data；这些一律归 `apps/user_app/pyproject.toml`。
- 应用依赖库本身（`rhosocial-user`）、框架（`rhosocial-agentplane[web]`）以及它直接
  import 的第三方包；两者都按裸名声明，开发时以本地路径安装。
- 镜像构建同时安装两个发行包（`pip install --no-deps . apps/user_app`），并把 `apps/`
  复制进镜像（见 `Dockerfile`）。测试、CI 的 `PYTHONPATH` 必须含
  `apps/user_app/src`，否则 `rhosocial.user_app` 无法解析。
- 拆分的守门测试是 `tests/user_app/test_packaging_split.py`。

### 职责边界：认证 + 自助，不定义授权语义

- **账号与凭证**的权威是 Keycloak；user_app 不存口令、不做 MFA。
- user_app 只负责**认证与会话**（`login` / `callback` / `logout` / `continue` /
  `step-up`、`userinfo`）和**自助**（账户页、locale/timezone/currency 偏好、自己的
  会话列表/撤销）。它**不定义角色、权限、组、成员关系**。
- **授权语义归 agentplane console**（`org` / `access` 模块）或业务方自己。没有
  console 的小组织用 **Keycloak 的 realm role / group** 表达简单角色，而不是让
  user_app 自建第二套模型。
- 现有 `/admin/*` 页面与 `rar-user role|permission|group` 的日常管理命令是
  **过渡形态**：console 的 `org`/`access` 落地后退役；CLI 只保留引导、诊断、
  恢复类命令（`init`、`doctor`、`db`、`break-glass`、`sync`、`integrity`）。
- 判断标准：改的是“谁能做什么” → console / 业务方；改的是“你是谁、你怎么登录、
  你的会话” → user_app。

- `app.py`：ActionSpec 清单（用户/组/角色/权限/审计）+ 静态 operator bearer。
- `web.py`：Keycloak authorization code + PKCE、签名会话 cookie、首登 JIT（本地用户 +
  `external_identities`）；只有已有外部身份链接或 `email_verified=true` 时才复用已有
  账户，未验证邮箱一律新建账号。REST 壳挂同一个 ASGI app；`/admin/*` 的用户/组/角色/
  审计页是**过渡形态**（见上节边界），由 `AsyncPermissionChecker` 守护，角色授予是
  CSRF 保护的 POST。
  `/` 账户页展示已关联外部身份，并可直接编辑 locale/timezone/currency 偏好。
  登录接受受信主机上的 `next` 回跳；`/auth/continue` 用 refresh token 续期
  `RHOSOCIAL_ACCESS`，再回到目标页面（tracker 的匿名跳转入口）。
  页面用 Jinja2 渲染，模板与静态资源随包分发。
- `templates/` + `static/`：一份共享基础模板、设计 token 样式表（含暗色模式）与
  本地 vendored HTMX 2.0.4。页面在没有 JS 时仍可用；HTMX 只做用户列表搜索的
  渐进增强（`/admin/users?q=` 在 `HX-Request` 下返回表格片段）。
  登录页不在这里：它是库的 `rhosocial.user.identity.web` 自带的那一份，本应用只提供
  它继承的基础壳（`base.html`）。
- 共享交互语义草案见根目录 `UI_CONTRACT.md`：python-user 是首个实现，tracker 是
  第二个；两边稳定后再抽取为中立的 `rhosocial-webui` 包，不提前冻结模板 API。
- 界面文案走 gettext：`en` 是源语言；随包交付联合国六种工作语言（见下条）。语言优先级为
  `RHOSOCIAL_LOCALE` cookie > `Accept-Language` > `en`。`.po` 运行时加载，后续可切
  `.mo`。新增文案后在 `apps/user_app` 下提取并更新各语言目录：

  ```powershell
  pybabel extract -F babel.cfg `
    -o src/rhosocial/user_app/locales/messages.pot src/rhosocial/user_app
  ```

  登录面自己的文案（表单标签与拒绝文案）属于库，目录在
  `src/rhosocial/user/identity/web/locales`，msgids 由
  `rhosocial.user.identity.web.catalogue` 的 `MESSAGE_IDS` 固定列出。
- **国际化与本地化（联合国六种工作语言）**：`en` / `zh_CN` / `ar` / `fr` / `ru` / `es`，
  目录在 `locales/<code>/LC_MESSAGES/messages.po`。
  - 中文一律按**现代汉语（简体中文）**交付：`zh`、`zh-CN`、`zh-TW`、`zh-HK`、
    `zh-Hans*`、`zh-Hant*` 全部归一化为 `zh_CN`；不提供繁体目录。
  - 其他语言**就近匹配**：先按主语言子标签匹配；近邻语言用显式表
    （`pt`/`gl`/`ca` → `es`，`uk`/`be` → `ru`，`fa`/`ur` → `ar`）；其余回落 `en`。
  - 阿拉伯语为 RTL：模板按当前语言输出 `<html dir="rtl">`；样式表不得用物理左右做
    布局关键规则，确有需要时加 `[dir="rtl"]` 覆盖。语言切换器位于顶栏，是下拉选择，
    列出六种语言的本语言名，当前语言即选中项。
  - 文案提取后逐条翻译，保留 `%(name)s` 占位符；目录必须是 UTF-8，禁止把控制台编码
    损坏的 `?` 写进 `.po`。
  - 测试覆盖：六种语言的归一化与上述变体、各目录可加载、每种语言一条代表串、
    阿拉伯语页面的 `dir="rtl"`。
- 退出是 CSRF 保护的 POST；`GET /auth/logout` 返回 405。清空两枚会话 cookie 后优先
  跳到 Keycloak 的 end-session，再回到 `/auth/signed-out`。
- Web 错误以稳定 `code` + `params` 传递（`errors.py`），模板按当前语言翻译；异常原文
  只进日志，不渲染到页面。时间等规范值由表现层格式化。
- `bootstrap.py`：从 `Settings.connection` 解析后端并绑定全部 Async 模型。
- `serve.py`：`RHOSOCIAL_USER_*` 环境变量 → `Settings`。
- `profile.py`：库的可选信息表 `rhosocial.user.models.identity.profile` 的复用入口
  （`user_infos`：username/email/display_name/status；以 `user_id` 指向
  `identity.users`），并注册应用的策略标签/清除/导入钩子。
- `preferences.py`：应用表 `app_user_preferences`，保存规范代码
  （BCP 47 locale、IANA 时区、ISO 4217 货币）；展示层负责翻译与格式化。
- `contacts.py`：`app_user_contacts`（手机号 + 验证标记）、
  `app_user_sensitive`（身份证号、住址）、`app_user_social_accounts`
  （微信/Google/Facebook/Microsoft/GitHub，仅登记，不作登录链接）。
- `models.py`：派生 `AppUser(User)` / `AsyncAppUser`，混入 `info` /
  `preferences` 两个 1:1 关系，是应用挂接自有数据的参考写法。
- `links.py`：`user_with_profile` 关系工厂；框架的 `rhosocial.user.models.links` 不再含 profile。
- `management.py`：协议无关的管理操作（用户资料、角色、组、权限）；框架只提供
  checker / models 等原语，门面属于应用组合根。
- `migrations.py`：`create_user_app_tables`（v004）建立在核心迁移之后；
  `run_migrations` 一次运行框架 + 应用两组。`user_infos` 随框架 identity 组
  一起建（应用组只建 `app_user_preferences` 及其后续表）。

```bash
uvicorn rhosocial.user_app.web:from_environment --factory --host 0.0.0.0 --port 8000
```

关键环境变量：`RHOSOCIAL_USER_CONNECTION`、
`RHOSOCIAL_USER_OIDC_ISSUER/CLIENT_ID/CLIENT_SECRET/REDIRECT_URI`、
`RHOSOCIAL_USER_SESSION_SECRET/COOKIE/SECURE`、`RHOSOCIAL_USER_STATIC_BEARER`（REST/CLI 开发用）、
`RHOSOCIAL_USER_LOGIN_MODE=local`（独立/单人部署：用户名 + 密码登录；默认 `oidc` 走
Keycloak，`auto` 在未配置 issuer/client id 时选 local）、
`RHOSOCIAL_USER_BOOTSTRAP_ADMIN_SUB` / `RHOSOCIAL_USER_BOOTSTRAP_ADMIN_EMAIL`（首次登录授予
`identity_admin`，留空则不自动授权）。
`RHOSOCIAL_USER_KEYCLOAK_ADMIN_URL/REALM/CLIENT_ID/CLIENT_SECRET` 配置一个具备
`manage-users` 的服务账号；配置后禁用/启用本地账户会先同步 Keycloak
（`enabled=false` + 撤销会话），失败则拒绝本地状态变更。
`RHOSOCIAL_USER_KEYCLOAK_ADMIN_AUTH_REALM` 是**签发服务账号令牌的 realm**（默认与目标
realm 相同）；Keycloak 的管理端点在目标 realm，而服务账号通常挂在 `master`，
两者分开配置。`RHOSOCIAL_USER_KEYCLOAK_ADMIN_USERNAME/PASSWORD` 是只在本机联调时可用的
替代方式：不配客户端密钥时用该管理员账号的密码授权取得令牌。生产仍应有专用的
`manage-users` 服务账号，且只授予管理**目标 realm** 所需的最小角色。
`RHOSOCIAL_USER_TRACKER_SYNC_URL` / `RHOSOCIAL_USER_TRACKER_SYNC_TOKEN` 可选地同步 tracker 的
`ghat_users.disabled_at`；同步失败进入 `app_sync_events` outbox，由 Web lifespan
或 `rar-user sync flush` 重试。
`RHOSOCIAL_USER_BREAK_GLASS_REQUEST_TOKEN` /
`RHOSOCIAL_USER_BREAK_GLASS_APPROVE_TOKEN` 是双人恢复的两个独立密钥；请求默认 15 分钟过期，
批准后写审计。
本地纯 HTTP 调试时设 `RHOSOCIAL_USER_SESSION_SECURE=false` 并显式给出
`RHOSOCIAL_USER_STEP_UP_ACR` 指定 `/auth/step-up` 向 Keycloak 请求的认证上下文（留空则不指定）；该端点用 `prompt=login` 与 `max_age=0` 强制重新认证，然后回到受信的 `next`。资源服务器根据令牌里的 `auth_time` / `acr` 判断证据是否足够，本地会话 cookie 不回答这个问题。
`RHOSOCIAL_USER_OIDC_REDIRECT_URI=http://.../auth/callback`；生产走 TLS 时保持默认 `true`。

以上变量名统一为 `<BRAND>_USER_<FIELD>`（`<BRAND>` 取自 `APP_BRAND`，默认 `RHOSOCIAL`）；
无品牌前缀的旧名（`USER_<FIELD>`）在本次发布仍作为别名接受，下个版本移除。

### 独立（本地）身份面

单人/临时部署可以不接 Keycloak：`RHOSOCIAL_USER_LOGIN_MODE=local` 时
`GET/POST /auth/login` 是用户名 + 密码表单（凭证来自 `password_auths`，校验为
scrypt + 常量时间比较），`POST /auth/logout` 照旧是 CSRF 保护的 POST。

- 两种模式共用**同一个** HMAC 编解码器：`rhosocial.user.identity.session.SessionCodec`；
  OIDC 会话 cookie 仍由 `user_app.session` 编码，独立会话 cookie 是另一版本
  （`v=3`），二者不会互相误认。
- 独立会话 cookie 只带 `sub`（本地 user id）、`issued_at`、`expires_at`、
  `session_epoch`（另加格式版本 `v`）；属性为 host-only、`HttpOnly`、`SameSite=Lax`、
  `Path=/`，`Secure` 按 `RHOSOCIAL_USER_SESSION_SECURE`。
- **节点无状态**：没有进程内会话表，也没有每进程密钥；每次校验都重读
  `users.session_epoch` 与 `user_infos.status`。`set_password` / `set-password`、以及
  **任何** profile status 变更（CLI `user activate|deactivate`、REST / Web 编辑）都会
  bump `session_epoch`，旧 cookie 随即失效。
- **status 是状态转移，不是属性写入**：唯一路径是 `ProfileRecord.set_status` /
  `AsyncProfileRecord.set_status`（`set_profile_status` / `set_profile_status_async`），
  它在**同一个事务**里写 status 并 bump epoch。因此 `active -> disabled` 之后即使再
  `disabled -> active`，停用前签发的 cookie 仍然失效（不能被"重新启用"复活）；
  值未变化的写入不 bump，避免一次冗余写把所有人登出。`update` /
  `update_identity` 的 `status` 参数走这条路径，其余字段写入永不动 epoch。
- **默认要求信息行**：`UserAccountSource` / `AsyncUserAccountSource` 默认
  `require_profile=True`；没有 `user_infos` 行即 `NO_PROFILE_STATUS`，登录、会话与令牌
  一律拒绝。不维护信息行的部署必须显式 `require_profile=False`（未给 `status_model` 时
  同样如此，否则构造即报错）。`rar-user token issue` 对不可用账号直接拒绝签发。
- 其他服务（cms / llm-center）从库导入
  `rhosocial.user.identity.session.AsyncLocalSessionVerifier`，自备账号状态源
  （`AsyncUserAccountSource(status_model=...)` 或自己的实现），不要只信 cookie 的声明。
- **账号开通是一个事务**：`rhosocial.user.models.identity.profile.create_account` /
  `create_account_async` 在**同一个事务**里写 `users` + `user_infos` +（可选）
  `password_auths`，中途任何失败都不留半条账号（旧的两步写法会留下只有锚点与信息、
  没有凭证的账号）。`rar-user user create --password` 走这一个入口；新账号 epoch 保持 0
  （尚未签发任何 cookie），轮换仍走 `set_password`。
- 建表仍走命名查询；`users.session_epoch` 在模型声明里（默认 0），新库随
  `CREATE TABLE` 带出。已有库需要一次 `ALTER TABLE users ADD COLUMN session_epoch
  integer NOT NULL DEFAULT 0`（本仓库未提供该迁移函数）。

#### 可挂载的登录面（`rhosocial.user.identity.web`）

直属部署的登录页是**库组件**，不是 `user_app` 的私货：cms / llm-center / tracker /
email / schedule / contact 在自己的进程里挂同一份 router，各自一个 origin、各自的
host-only cookie，不额外起容器，也不用父域 cookie。

```python
from rhosocial.user.identity.web import (
    LocalLoginCookie, LocalLoginCsrf, LocalLoginLocale, LocalLoginSurface,
)

surface = LocalLoginSurface(
    usernames=<UsernameLookup>,            # 可选；默认按 user_infos.username 查 users
    passwords=<PasswordCheck>,             # check(user, password) / refuse(password)
    accounts=AsyncUserAccountSource(status_model=<应用的状态模型>),
    secret=<会话 HMAC 密钥>,
    cookie=LocalLoginCookie(name=..., secure=..., samesite="lax", path="/",
                            max_age=..., domain=""),
    csrf=LocalLoginCsrf(cookie_name=..., form_field=..., same_site="lax",
                        secure=..., domain=""),
    templates=<Jinja2Templates | 目录 | locale -> Jinja2Templates>,
    base_template="base.html",             # 页面 extends 宿主的基础壳
    locale=LocalLoginLocale(cookie_name="RHOSOCIAL_LOCALE"),
)
surface.mount_assets(app)                  # /static/webui（已挂则跳过）
app.include_router(surface.router)         # GET/POST /auth/login、POST /auth/logout
```

- 形参**没有默认值**：cookie 名、secret、域名等部署值只能由宿主的 settings 模块给出。
  唯一的例外是 `usernames`：省略时用库自带的 `LocalProfileUsernameLookup`，按
  `user_infos.username` 解析 `users` 行；自有目录表的宿主仍可传入自己的 seam。
- `templates` 三种形态：单个 `Jinja2Templates`（单语宿主）、宿主模板目录、或
  `locale -> Jinja2Templates` 工厂（`user_app` 用它，按语言一份环境，避免 gettext 竞争）。
  库自己的 `login.html` 与六种语言的登录文案随库分发，loader 中库目录排在宿主之前。
- 页面用 `rhosocial.webui` 的共享类（`card` / `field` / `button`）；`mount_assets`
  把 `/static/webui` 挂到本进程，隔离网络也能渲染。
- FastAPI / Jinja2 / Babel 都是**可选依赖**（库的 `[web]` extra）：`import
  rhosocial.user.identity.web` 在没装它们的进程里照样成功，构造 surface 才需要。
- `user_app` 只在 `local` 模式挂这份 router；`oidc` 模式仍由应用自己的
  `/auth/login`（跳转）与 `/auth/logout`（end-session）回答，两条分支互斥。

#### 本地不透明令牌（MCP / REST 的凭据）

直属部署没有授权服务器，但 MCP / REST 面仍要认人：

```python
from rhosocial.user.models.identity.token import AsyncLocalTokenVerifier
verifier = AsyncLocalTokenVerifier(
    AsyncUserAccountSource(status_model=AsyncUserInfo),
    resource="https://crm.example/mcp",     # 本资源服务器的标识
)
```

`verify(token) -> LocalTokenPrincipal | None`、`verify_token(token) -> LocalAccessToken | None`
（MCP SDK 的 `AccessToken` 属性形状）与 `metadata() -> None`（没有可发现发行者），
即另一个服务把它接到 `CredentialSource` 位置即可。`resource` 是部署值（默认空串保持旧行为），
会被写到 principal 与 `verify_token` 的返回上：MCP SDK 会比较它并拒绝不一致，因此资源
服务器直接在这里表明身份，不必再包一层。返回的 principal 字段与框架
`Principal` 同名（`subject` / `scopes` / `has_scope` / `central_user_id`），但库不 import
框架。

- 表 `local_tokens`（域 `identity`）：`user_id`（FK users，cascade）、`token_hash`
  （SHA-256，UNIQUE）、`scopes`（空格分隔）、`expires_at`、`revoked_at`。**每张表只有
  一份定义**：模型在 `rhosocial.user.models.identity.token`，`rhosocial.user.models.impl.postgres.migration.IdentityTables`
  随既有迁移组建出，`rar-user init` 也包含它。
- **行模型可注入**：四个入口（`LocalTokenIssuer` / `AsyncLocalTokenIssuer` /
  `LocalTokenVerifier` / `AsyncLocalTokenVerifier`）都有 `token_model=`，默认就是随库交付的
  `LocalToken` / `AsyncLocalToken`，不传时输出逐字段不变。替代模型需提供
  `id`、`user_id`、`token_hash`、`scopes`、`expires_at`、`revoked_at` 与按 `token_hash`
  选择的 `c` 代理，并具备本轨道上的 `save` / `find_one` / `query().where(…).all()`。
- 原始令牌只在签发时出现一次（`rar-user token issue` 写 stdout，摘要写 stderr），库里
  只有摘要；撤销是写 `revoked_at`，不是删行。
- 校验每次都读行 + 账号：过期、已撤销、账号被禁用/删除，一律拒绝。
- 会话 cookie 与令牌互不相认（不同格式、不同校验路径），测试守住这一点。

### 本地开发数据库（固定）

本机开发统一使用上游 PostgreSQL 测试场景
`python-activerecord-postgres/tests/config/postgres_scenarios.yaml` 中的
`postgres_exts_19`（服务器 `private-postgres-test.private-test.invalid`）。**同一个服务器上按用途分库**，
不要多个用途共用一个数据库：

| 用途 | 命名连接 | 数据库 | 谁在用 |
|---|---|---|---|
| 应用开发数据 | `connections.local_exts_19_dev` | `user_dev` | Web、CLI、示例组织 |
| 自动化测试 | `connections.local_exts_19` | `test_db` | `tests/`（fixture 会 `drop_all`） |

`tests/config/local_scenarios.yaml` 把两者都注册为命名连接；该文件与真实连接值均不入库。
**测试库的表会被测试清空**，所以应用进程绝不能指向测试库；反过来，测试也不该写开发库。
从 worktree 运行 CLI 时：

```powershell
$env:PYTHONPATH='src;tests'
$env:RHOSOCIAL_USER_CONNECTION='connections.local_exts_19_dev'
$env:RHOSOCIAL_USER_BACKEND='rhosocial.activerecord.backend.impl.postgres'
rar-user init --skip-existing
rar-user sample seed
```

Web 进程用同一个 `RHOSOCIAL_USER_CONNECTION`，不要另配一套数据库。

同组的 tracker 用另一组库：开发数据 `ghat`，测试 `ghat_test`（由测试 fixture 自建）。
新建用途时先 `create database`，再在 `tests/config/local_scenarios.yaml` 里登记一个
命名连接；不在任何仓库里写死数据库名之外的真实凭据。

本地开发用一个固定主机名（例如 `<local-host>`）：user-app 8081、Keycloak 8082、
tracker rest/webhook/web/mcp 8083–8086 只是一组不冲突的建议端口；只有主机名相同才能
共享会话 cookie（端口不影响 cookie）。具体主机名只写在本机未跟踪的 `.env` 里。
会话 cookie 有两枚：`RHOSOCIAL_SESSION`（本地签名会话，只存 `sub`/`name`/`email`/`exp`）
与 `RHOSOCIAL_ACCESS`（Keycloak access token，供 tracker 作为资源服务器本地验签）；
两者都不含 token 之外的身份结论，角色每次从本地 RBAC 图查询，撤销即时生效。

## 容器镜像

`Dockerfile` 需要四个兄弟仓库作为命名构建上下文，因为它们都不在包索引上，且 core 的
最新线 `feature/backend-suggestions` 尚未合入 release；它需要配套的
`feature/activerecord-migration` 后端（release/dev17 仍在导入旧的 `TableNameMixin`）。
`agentplane-webui` 提供 `/static/webui` 的 tokens.css / base.css。

```powershell
$env:AGENTPLANE_CONTEXT = "..\python-agentplane"
$env:WEBUI_CONTEXT = "..\agentplane-webui"
$env:ACTIVERECORD_CONTEXT = "..\python-activerecord"
$env:ACTIVERECORD_POSTGRES_CONTEXT = "..\python-activerecord-postgres"
docker buildx bake --load

# 不用 bake 时
docker build --build-context agentplane=..\python-agentplane `
  --build-context webui=..\agentplane-webui `
  --build-context activerecord=..\python-activerecord `
  --build-context activerecord-postgres=..\python-activerecord-postgres `
  -t user-app:local .
```

`images.yml` 手动发布 `vistart/user-app:latest` 与阿里云镜像；四个 `*_ref` 输入决定
把兄弟仓库的哪个分支打进镜像。`.dockerignore` 把 `agentplane/` 与 `siblings/` 排除出
主上下文，命名上下文仍然可用。

## 快速参考

| 操作 | 命令 |
|------|------|
| 测试 | `$env:PYTHONPATH='src;apps/user_app/src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q` |
| lint | `.\.venv3.14\Scripts\ruff.exe check src/ apps/ tests/` |
| 构建（仅库） | `.\.venv3.14\Scripts\python.exe -m build` |
| 构建（应用，不发布） | `cd apps/user_app; ..\..\..\.venv3.14\Scripts\python.exe -m build` |

> 后端包 FQN 约定（activerecord ≥ 1.0.0.dev30）：`USER_TEST_BACKEND` 直接写后端包根
> （如 `rhosocial.activerecord.backend.impl.postgres`），类从 `<fqn>.backend` 解析、
> 连接配置从 `<fqn>.config` 解析。`impl.<backend>` 本身是 PEP 420 开放包，不导出任何类。

## 相关仓库

- `python-activerecord` — ORM 核心（上游）
- `python-activerecord-postgres` — 后端实现（唯一受支持后端）
- `python-activerecord-rbac` — 本项目前身（已转私有归档）
