# CLAUDE.md — python-user (rhosocial-user) 开发说明

## 项目定位

基于 `rhosocial-activerecord` 的**身份 + RBAC 授权库**，以可组合套件形态交付：
基础实体最小化，能力模块按需引入。

- **发行名**: `rhosocial-user`（PyPI），仓库名 `python-user`
- **版本**: 仅定义于 `pyproject.toml`
- **Python**: >= 3.8
- **上游依赖**: `rhosocial-activerecord>=1.0.0.dev30`
- **支持后端**: SQLite / PostgreSQL / MySQL / MariaDB；Firebird 尽力而为；
  Oracle、SQL Server 与 ClickHouse/BigQuery/Snowflake 明确不支持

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
├── identity/          # User 最小行 + 自带 DDL
│   ├── models.py      #   User / AsyncUser + 建表 builder
│   ├── profile.py     #   【可选】user_infos + helper + 建表 builder
│   ├── password.py    #   【可选】密码凭证 + 建表 builder
│   └── federation.py  #   【可选】外部身份链接 + 建表 builder
├── rbac/              # 授权核心
│   ├── models.py      #   Role/Permission/UserRole/RolePermission + 建表 builder
│   ├── checker.py     #   PermissionChecker / AsyncPermissionChecker
│   ├── policy.py      #   export_policy / import_policy
│   ├── groups.py      #   【可选】RBAC1 组继承 + 建表 builder
│   ├── rebac.py       #   【可选】Zanzibar 关系元组 + 建表 builder
│   └── audits.py      #   【可选】决策审计 + 建表 builder
├── audit/             # 【可选】实体变更审计（audit_log + 事件订阅）
├── cli/               # 全局接口层（组合根，两级命令）
├── events.py          # 叶子事件总线（audit/SIEM/webhook 同源分流）
├── links.py           # 可选关系工厂（跨模块关联的官方姿势）
├── _ddl.py            # 表注册表 + create_all/drop_all 引擎
└── schema.py          # 公共聚合入口（registered_domains 等）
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
7. **跨后端兼容**: 模型定义不分叉（差异归方言/适配器/连接配置层）；
   参与 UNIQUE/PK 的文本列必须有界（`VarCharType(n)`），不能用 `TextType`
8. **文件头路径注释**: 每个 .py 首行为自身路径注释
9. **分层与依赖方向**：
   - `identity` 零内部依赖；`rbac` → `identity` 允许；任何模块永不 import `cli/`
   - 基础实体**零关系描述符**；跨模块关系一律经 `links.py` 工厂组合
   - 可选模块（profile / password / federation / groups / rebac / audits / audit）
     只在被 import 时注册表与模型
10. **模块注册制 schema**：模块被 import 时向 `_ddl.TABLE_BUILDERS` 注册
    builder；`create_all` 只建已注册表（采用即导入）
11. **DDL 与模型同文件**：每个 ActiveRecord 模块自带建表 builder（`register_table`
    装饰在模型旁），不另设 `schema.py`；跨模块聚合只存在于根 `schema.py`
12. **示例可替换**：`user_infos` 是可选示例模块，应用可用自己的 1:1 模型替代；
    helper 支持 `model=` 参数，不写死

## 测试数据库配置（只留在本地）

真实连接配置**不入库**。`tests/config/` 已被 `.gitignore` 覆盖，里面放
`*_scenarios.yaml`（格式与 `python-activerecord-*` 各后端的
`tests/config/<backend>_scenarios.yaml` 一致）与可选的 `postgres_root.pem`：

```
tests/config/mysql_scenarios.yaml
tests/config/mariadb_scenarios.yaml
tests/config/postgres_scenarios.yaml
tests/config/firebird_scenarios.yaml
```

`tests/connections.py` 在 import 时读取这些文件并注册
`connections.<scenario>` 命名连接；也可用 `USER_SCENARIOS_CONFIG_PATH`
指定单个文件、`USER_SCENARIOS_CONFIG_DIR` 指定目录。
模板见 `tests/config.example.yaml`（只有占位值）。

CI 不需要本地文件，也不用 secret：每个 server job 用 GitHub Actions
service containers 起数据库（`postgres:18` / `mysql:9.7` / `mariadb:13.0` /
`firebirdsql/firebird:5`），并在测试前把 scenario YAML（`127.0.0.1` + 一次性口令）
`cat` 进 `tests/config/`——与上游 backend 仓库的 workflow 完全同一套做法。

## CLI（rar-user）

两级命令 + FQN 契约（`--backend/--connection` > `USER_BACKEND/`
`USER_CONNECTION` 环境变量 > 由连接配置推导后端）：

```
rar-user init --skip-existing    # 幂等建表（created/skipped 报告）
rar-user schema show             # 已注册表清单（部署预检）
rar-user user create|list|show|activate|deactivate|set-password
rar-user role create|list|assign|revoke
rar-user permission grant|revoke|list
rar-user check [--explain] / matrix
```

## 快速参考

| 操作 | 命令 |
|------|------|
| 测试 | `$env:PYTHONPATH='src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q` |
| lint | `.\.venv3.14\Scripts\ruff.exe check src/ tests/` |
| 构建 | `.\.venv3.14\Scripts\python.exe -m build` |

> 后端包 FQN 约定（activerecord ≥ 1.0.0.dev30）：`USER_TEST_BACKEND` 直接写后端包根
> （如 `rhosocial.activerecord.backend.impl.mysql`），类从 `<fqn>.backend` 解析、
> 连接配置从 `<fqn>.config` 解析。`impl.<backend>` 本身是 PEP 420 开放包，不导出任何类。

## 相关仓库

- `python-activerecord` — ORM 核心（上游）
- `python-activerecord-{mysql,postgres,...}` — 后端实现
- `python-activerecord-rbac` — 本项目前身（已转私有归档）
