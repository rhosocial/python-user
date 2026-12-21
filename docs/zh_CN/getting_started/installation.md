# 安装

## 环境要求

- Python >= 3.10
- `rhosocial-activerecord` 取自 `release/v1.0.0.dev30` 分支
  （在 `pyproject.toml` 中以 git URL 固定；尚未使用 PyPI 发行版）
- PostgreSQL 后端包（也可通过下方 extra 安装）：

| 后端 | 包 | 驱动 |
|---|---|---|
| PostgreSQL | `rhosocial-activerecord-postgres` | `psycopg[binary]` |

PostgreSQL 是唯一受支持的后端。SQLite 随 `rhosocial-activerecord` 内置，
仅供纯逻辑测试套件使用，不是部署目标。

## 从源码安装

核心 ORM 已固定到 git 分支，先安装它（或让 `pip install -e .` 解析
`pyproject.toml` 中声明的直接 URL）：

```bash
pip install "rhosocial-activerecord @ git+https://github.com/rhosocial/python-activerecord.git@release/v1.0.0.dev30"
pip install -e .
```

再通过 extra 安装后端：

```bash
pip install -e ".[postgres]"
```

## 开发安装

在源码目录中使用与 `pyproject.toml`、`.github/workflows/test.yml` 一致的
release ref，保证改动立即生效：

```bash
pip install -e ../python-activerecord                 # release/v1.0.0.dev30
pip install -e ../python-activerecord-postgres        # 唯一后端 extra
pip install -e ".[dev]"
```

## 本项目的可选依赖

| Extra | 安装内容 |
|---|---|
| `dev` | `pytest`、`pytest-asyncio`、`aiosqlite`、`pyyaml`、`httpx`、`fastapi`、`uvicorn`、`jinja2`、`python-multipart`、`ruff`、`mypy`、`black`、`isort` |
| `local` | 随包 Web 应用的依赖：`fastapi`、`uvicorn`、`jinja2`、`python-multipart`、`babel`、`httpx` |
| `postgres` | `rhosocial-activerecord-postgres`（固定的后端分支） |

`dev` 里仍保留 `aiosqlite`，因为纯逻辑套件跑在内存 SQLite 上。
密码哈希使用标准库（`hashlib.scrypt`）。

## 验证安装

```python
import rhosocial.activerecord as ar
import rhosocial.user.identity as identity
print(list(ar.__path__))               # 编辑安装应指向本地源码树
print(identity.User.table_name())      # "users"
```

下一步：[快速开始](quick_start.md)。
