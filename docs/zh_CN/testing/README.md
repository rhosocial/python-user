# 本地测试

测试套件默认使用内存 SQLite，不需要任何外部服务。

```bash
# Windows PowerShell
$env:PYTHONPATH='src;tests'; .\.venv3.14\Scripts\python.exe -m pytest tests/ -q

# Linux / macOS
PYTHONPATH=src:tests .venv3.14/bin/python -m pytest tests/ -q
```

`PYTHONPATH` 必须包含 `tests`，因为 fixture 会从那里解析后端包与命名连接。

## 连真实数据库跑

连接配置**只留在本地**、绝不提交：`tests/config/` 在本仓库与各后端仓库中
都被 gitignore。格式见 `tests/config.example.yaml`；把目标后端的配置复制成
`tests/config/<backend>_scenarios.yaml` 后运行：

```bash
export USER_TEST_BACKEND=rhosocial.activerecord.backend.impl.postgres
export USER_TEST_CONNECTION=connections.postgres_18
PYTHONPATH=src:tests pytest tests/rbac -q
```

`tests/connections.py` 在 import 时加载 `tests/config/` 下所有
`*_scenarios.yaml`，并把每个 scenario 暴露成 `connections.<scenario>`。
覆盖方式：`USER_SCENARIOS_CONFIG_DIR`（目录）或
`USER_SCENARIOS_CONFIG_PATH`（单文件）。

显式指定 `USER_TEST_CONNECTION` 却无法解析时，fixture 会**失败**而不是
skip——"静默全 skip"会让绿色毫无意义。

## Firebird

- `firebird-driver` 需要原生客户端（`libfbclient2` 或等价物）。
- 加载器先用 scenario 文件里的数据库路径；若服务器无法打开或创建，
  则回退到 `/tmp` 下的每会话数据库（本地开发服务器不能写
  `/var/lib/firebird/data`）。

## 基准

`tests/rbac/test_rbac_benchmark.py` 被默认的
`addopts = -m "not benchmark"` 排除；需要时显式运行：

```bash
PYTHONPATH=src:tests pytest tests/rbac -m benchmark -s
```

## CI 说明

仓库 workflow 用 GitHub Actions service containers
（`postgres:18`、`mysql:9.7`、`mariadb:13.0`、`firebirdsql/firebird:5`）
与 SQLite 跑同一套件。每个 server job 在运行时把自己的 scenario YAML 写入
`tests/config/`——不提交任何文件，也不涉及 secret。
