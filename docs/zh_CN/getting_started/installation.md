# 安装

## 环境要求

- Python >= 3.8
- `rhosocial-activerecord >= 1.0.0.dev30`
- 一个后端包：

| 后端 | 包 | 驱动 |
|---|---|---|
| SQLite | `rhosocial-activerecord` 内置 | `sqlite3`（标准库） |
| PostgreSQL | `rhosocial-activerecord-postgres` | `psycopg[binary]` |
| MySQL | `rhosocial-activerecord-mysql` | `mysql-connector-python` |
| MariaDB | `rhosocial-activerecord-mariadb` | `mariadb` |
| Firebird | `rhosocial-activerecord-firebird` | `firebird-driver` + 原生客户端 |

## 从 PyPI 安装

```bash
pip install rhosocial-user
pip install rhosocial-activerecord-postgres   # 按需选择后端
```

## 开发安装

在源码目录中，用本地路径安装核心与后端，保证改动立即生效：

```bash
pip install -e ../python-activerecord
pip install -e ../python-activerecord-postgres   # 可选
pip install -e ".[dev]"
```

## 本项目的可选依赖

`[dev]` 会安装 `pytest`、`pytest-asyncio`、`aiosqlite`、`pyyaml`、`ruff`、
`mypy`、`black`。库本身除了核心 ORM 之外没有额外依赖；
密码哈希使用标准库（`hashlib.scrypt`）。

## 验证安装

```python
import rhosocial.activerecord as ar
import rhosocial.user.identity as identity
print(list(ar.__path__))               # 编辑安装应指向本地源码树
print(identity.User.table_name())      # "users"
```

下一步：[快速开始](quick_start.md)。
