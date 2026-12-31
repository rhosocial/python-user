# 二次开发规范

本库当前的 ActiveRecord 实体划分（`identity` / `rbac` / `audit` 三个域，
基础实体 + 可选能力模块）是稳定的设计边界。二次开发应**沿用这些边界**，
而不是重组实体、复制源码或在业务包里另建一套平行实现。

> **总原则：扩展靠"组合 + 注册 + hook"，不靠修改上游。**
> 任何需要改动 `src/rhosocial/user/` 才能满足的需求，都先考虑能否用
> 继承、`model=` 参数、`sources` 参数、事件订阅或关系工厂完成。

## 规约速览

1. 业务代码放进自己的包；不直接修改库源码。
2. `identity` 零内部依赖；`rbac` 可依赖 `identity`；任何业务模块不得 import `cli/`。
3. 模型直接继承 ActiveRecord / AsyncActiveRecord；字段声明写在模型旁，不给 SQL。
4. 文本主键/唯一列必须用有界 `VarCharType(n)`；唯一性由数据库约束保证。
5. 查询一律走表达式系统，严禁 SQL 字符串拼接。
6. sync/async 完全对称：同名字段/方法，异步版加 `Async` 前缀。
7. 基础实体不声明跨模块关系描述符；跨模块导航一律用 `links.py` 工厂组合。
8. 建表只消费"已注册模型"；DDL 事实来自声明，构句交给 `base.derivation`。
9. 版本化部署用 `@migration` 函数（版本 + 依赖 + 组事务），DDL 后清内省缓存。
10. 副作用走事件总线，订阅者 fail-open，绝不阻塞鉴权决策路径。
11. CLI 遵守 FQN 契约与返回码约定；下层永不依赖 CLI。
12. 提交前跑测试与 lint；测试连接配置只留在本地。

下面逐条展开。

## 一、包与分层边界

`rhosocial.user` 是 **PEP 420 开放命名空间**：没有门面模块，import 一个模块
既暴露 API，也注册它的表。自己的扩展包应独立命名（例如 `myapp/authz/`），
通过公开 API 与本库交互：

```python
# myapp/authz/models.py —— 自己的表，自己的注册域
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord
from rhosocial.user._sources import register_source

@register_source("myapp")
class AppPermission(ActiveRecord):
    ...

class AsyncAppPermission(AsyncActiveRecord):
    ...
```

依赖方向是硬约束：

| 规则 | 说明 |
|---|---|
| `identity` 零内部依赖 | 核心身份模型不知道 RBAC、审计、事件总线的存在 |
| `rbac` → `identity` 允许 | 授权层可以解析用户 |
| 业务模块永不 import `cli/` | CLI 是组合根，依赖下层；反向依赖会引发循环 |
| 核心模块不 import 可选模块 | `groups` / `rebac` / `audits` 只在被应用 import 时注册 |

不要新增"统一门面"、"统一 schema 模块"或 per-model DDL builder——这三者
都会破坏 adopt-by-import 语义和可替换性。

## 二、新增模型与字段声明

模型直接继承 `ActiveRecord` / `AsyncActiveRecord`（可叠加 mixin），DDL 相关
事实以注记形式写在字段旁：

```python
# myapp/authz/models.py
from typing import ClassVar, Optional

try:
    from typing import Annotated
except ImportError:  # Python 3.8
    from typing_extensions import Annotated

from rhosocial.activerecord.base import (
    UseComment, UseConstraint, UseIndex, UseSqlType,
)
from rhosocial.activerecord.base.field_proxy import FieldProxy
from rhosocial.activerecord.backend.expression import ColumnUniqueConstraint
from rhosocial.activerecord.backend.expression.types import (
    TextType, VarCharType,
)
from rhosocial.activerecord.field import DefaultTimestampMixin
from rhosocial.user._sources import register_source
from rhosocial.activerecord.model import ActiveRecord


@register_source("myapp")
class AppTag(DefaultTimestampMixin, ActiveRecord):
    @classmethod
    def table_name(cls):
        return "app_tags"

    # 参与 UNIQUE / PK 的文本列必须有界，不能用 TextType
    code: Annotated[str, UseSqlType(VarCharType(length=64)),
                     UseConstraint(ColumnUniqueConstraint),
                     UseIndex()]
    note: Annotated[Optional[str], UseSqlType(TextType())] = None

    c: ClassVar[FieldProxy] = FieldProxy()
```

约束细节：

- 唯一性由数据库约束保证（`ColumnUniqueConstraint` / `TableUniqueConstraint`
  或复合主键），不要只靠应用层"先查再插"。
- 连接表去重靠复合 PK（`CompositePKMixin` + `primary_key()` 返回列元组），
  参见 `rbac.UserRole`。
- 模型里不写 `CREATE TABLE` / `ALTER TABLE`；语句由
  `rhosocial.activerecord.base.derivation` 根据声明生成。
- 查询一律走表达式系统：`model.query().where(model.c.code == value).all()`；
  禁止 f-string 拼 SQL。
- sync/async 对称：异步孪生类同名加 `Async` 前缀、同表名、同字段；
  只有同步模型用 `@register_source` 注册（注册表按表名索引）。
- 每个 `.py` 首行写自身路径注释；行宽不超过 100 字符。

## 三、替换示例信息表与扩展字段

`user_infos` 是示例实现，业务应定义自己的 1:1 模型并传给 helper 的 `model=`
参数，而不是改它：

```python
from rhosocial.user.models.identity.profile import create_user, find_by_username

alice = create_user("alice", "a@x.io", model=AppUserInfo)
find_by_username("alice", model=AppUserInfo)
```

替换时必须保持形状不变：

- 主键 `user_id`，`pk_auto_generated()` 返回 `False`；
- 保留 `username` / `email` 的 `UNIQUE` 约束（或等价的标识符唯一约束）；
- 需要新列时写在自己的模型上，用 `create_all(backend, sources=[User, AppUserInfo])`
  精确控制建表集合——`sources` 里没有 `UserInfo` 就不会建 `user_infos`。

参见[示例信息表](../identity/profile.md)。

## 四、跨模块关系一律按需组合

基础实体（`User`、`Role` 等核心表）不声明跨模块导航描述符。需要
`user.info()` / `user.user_roles()` 时用 `rhosocial.user.models.links` 的工厂：

```python
from rhosocial.user.identity import User
from rhosocial.user.models.links import user_with_profile

LinkedUser = user_with_profile(User)
user = LinkedUser.find_one(1)
user.info().username
```

自己新增工厂时沿用同一套做法：

1. 用 `type()` 生成**子类**，不修改原模型；
2. 命名空间里同时注入描述符和 `__annotations__` 中的 `ClassVar[...]` 注解
   （核心元类靠它解析前向引用）；
3. 区分 sync/async，分别选 `HasOne/HasMany` 与 `AsyncHasOne/AsyncHasMany`；
4. 用缓存避免重复建类；可选模块的 link（如 `groups`）延迟 import。

```python
from typing import ClassVar

from rhosocial.activerecord.relation import HasOne

def user_with_app_tag(base=User):
    from .models import AppTag  # 延迟 import，保持可选

    ns = {
        "__annotations__": {"app_tag": ClassVar[HasOne[AppTag]]},
        "app_tag": HasOne(foreign_key="user_id"),
    }
    return type("Linked" + base.__name__, (base,), ns)
```

注意区分：同一域内的连接表关系（如 `UserRole.role`）可以保留描述符；
禁止的是把"用户 ↔ 可选模块实体"的关系写进基础实体。框架本身不 import
`links.py`，关系完全是消费侧的选择。

库不声明外键。多行不变量由事务保证：自己的多表写入用
`with backend.transaction():`（同步）或 `async with backend.transaction():`。

## 五、Schema 与迁移

建表流程是"注册 → 派生 → 执行"，二次开发不要另起一套：

```python
from rhosocial.user.models.impl.postgres.schema import (
    create_all, create_statements, registered_domains,
)

registered_domains()                       # 查看 {域: [表, ...]}
create_all(backend, sources=[User, AppUserInfo])   # 精确建表集合
create_statements(backend, sources=[...])   # 只拿语句不执行
```

迁移必须声明版本、依赖与异步变体，事务与顺序由组运行器负责：

```python
from rhosocial.activerecord.backend.migration import migration
from rhosocial.user.models.impl.postgres.migration import run_migrations

@migration(
    "v004_app_tables",
    dependencies=("v003_audit_tables",),
    async_variant="myapp.migrations:create_app_tables_async",
)
def create_app_tables(ctx):
    ctx.apply(*create_statements(ctx.backend, sources=[AppTag]))

run_migrations(backend, functions=(create_app_tables,),
               record_store="myapp-migrations.json")
```

迁移规则：

- 一个域一个版本；依赖指向上游版本，组事务保证原子性。
- DDL 执行后清内省缓存：`run_migration_group` 已统一调用
  `introspector.clear_cache()`；若自己写执行器，必须同样处理。
- 远端持久库在测试 fixture 开始前先 `drop_all`，否则残留表会让 UP 失败。
- 跨后端差异归方言/适配器/连接配置层；模型定义不分叉。
- 版本身份始终以 sync FQN 为准，`--async` 只切换实现。

## 六、事件与副作用

所有身份/RBAC 变更统一从 `rhosocial.user.events` 发出。它是叶子模块，
零内部依赖；发射方无条件调用，无订阅时是 no-op：

```python
from rhosocial.user import events

unsubscribe = events.subscribe("role.granted", my_handler)
# ...
unsubscribe()
```

- 审计表、webhook、SIEM 都是**同一个事件流的消费者**，不要在发射方写死消费者。
- 订阅者异常被吞掉（fail-open）：遥测绝不能破坏产生它的操作；
  也绝不阻塞鉴权决策路径。
- 同步用 `subscribe` / `emit`，异步用 `subscribe_async` / `emit_async`；
  测试中用 `clear()` 清空订阅。

## 七、CLI 扩展

`rar-user` 是两级命令 + FQN 契约：

- 后端/连接解析优先级：`--backend/--connection` > `RHOSOCIAL_USER_BACKEND` /
  `RHOSOCIAL_USER_CONNECTION` 环境变量 > 由连接配置推导。
- 正常结果写 stdout，错误写 stderr；返回码 `0` 成功、`2` 用法/FQN 错误、
  `4` 后端不可用、`7` 迁移状态冲突、`8` 迁移函数失败。
- `--dry-run` 输出 `-- <version> <statement>: <SQL>`；`--list` / `--plan`
  列版本、依赖与顺序；`--output json` 在 stdout 输出单个 JSON 对象。

扩展 CLI 时向 `cli/` 注册新命令，保持下层模块不 import `cli/`。

## 八、测试与提交前检查

```powershell
# Windows
$env:PYTHONPATH='src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q
.\.venv3.14\Scripts\ruff.exe check src/ tests/
```

```bash
# Linux / macOS
PYTHONPATH=src:tests .venv3.14/bin/python -m pytest tests/ -q
.venv3.14/bin/ruff check src/ tests/
```

提交清单：

- [ ] 真实连接配置只在 `tests/config/`（已 gitignore），模板留占位值。
- [ ] Windows 异步测试需要 SelectorEventLoop（`tests/conftest.py` 已设置策略）。
- [ ] 新模型同时提供 sync/async 孪生，字段与方法对称。
- [ ] 新表已注册、已纳入迁移、`registered_domains()` 可见。
- [ ] 唯一约束/PK 的有界类型检查通过，未引入 SQL 字符串拼接。
- [ ] 在 SQLite 与至少一个远端后端上跑过迁移与代表性 CRUD。
- [ ] 文档与源码同步：`docs/` 的中英文页面一并更新。

下一步：[架构](../introduction/architecture.md)。
