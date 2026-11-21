# 安装

## 环境要求

- Python >= 3.8
- `rhosocial-activerecord` 取自 `release/v1.0.0.dev30` 分支
  （在 `pyproject.toml` 中以 git URL 固定；尚未使用 PyPI 发行版）
- 一个后端包（也可通过下方 extras 安装）：

| 后端 | 包 | 驱动 |
|---|---|---|
| SQLite | `rhosocial-activerecord` 内置 | `sqlite3`（标准库） |
| PostgreSQL | `rhosocial-activerecord-postgres` | `psycopg[binary]` |
| MySQL | `rhosocial-activerecord-mysql` | `mysql-connector-python` |
| MariaDB | `rhosocial-activerecord-mariadb` | `mariadb` |
| Firebird | `rhosocial-activerecord-firebird` | `firebird-driver` + 原生客户端 |

## 从源码安装

核心 ORM 已固定到 git 分支，先安装它（或让 `pip install -e .` 解析
`pyproject.toml` 中声明的直接 URL）：

```bash
pip install "rhosocial-activerecord @ git+https://github.com/rhosocial/python-activerecord.git@release/v1.0.0.dev30"
pip install -e .
```

再通过 extra 安装后端：

```bash
pip install -e ".[postgres]"        # 或 mysql / mariadb / firebird
pip install -e ".[all-backends]"    # 全部六个后端
```

## 开发安装

在源码目录中使用与 `pyproject.toml`、`.github/workflows/test.yml` 一致的
release ref，保证改动立即生效：

```bash
pip install -e ../python-activerecord                 # release/v1.0.0.dev30
pip install -e ../python-activerecord-postgres        # 可选
pip install -e ".[dev]"
```

## 本项目的可选依赖

| Extra | 安装内容 |
|---|---|
| `dev` | `pytest`、`pytest-asyncio`、`aiosqlite`、`pyyaml`、`ruff`、`mypy`、`black` |
| `mysql` | `rhosocial-activerecord-mysql` @ `release/v1.0.0.dev20` |
| `mariadb` | `rhosocial-activerecord-mariadb` @ `release/v1.0.0.dev3` |
| `postgres` | `rhosocial-activerecord-postgres` @ `release/v1.0.0.dev17` |
| `firebird` | `rhosocial-activerecord-firebird` @ `release/v1.0.0.dev2` |
| `sqlserver` | `rhosocial-activerecord-sqlserver` @ `release/v1.0.0.dev3` |
| `oracle` | `rhosocial-activerecord-oracle` @ `release/v1.0.0.dev3` |
| `all-backends` | 以上全部六个 |

例如 `pip install -e ".[postgres,mysql]"`。SQL Server 和 Oracle 可安装，
但不在 schema/迁移测试范围内。密码哈希使用标准库（`hashlib.scrypt`）。

## 验证安装

```python
import rhosocial.activerecord as ar
import rhosocial.user.identity as identity
print(list(ar.__path__))               # 编辑安装应指向本地源码树
print(identity.User.table_name())      # "users"
```

下一步：[快速开始](quick_start.md)。
