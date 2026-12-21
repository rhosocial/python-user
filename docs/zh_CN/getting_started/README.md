# 快速上手

三步：安装、配置后端、创建用户与角色。

- [安装](installation.md)
- [快速开始](quick_start.md)
- [故障排查](troubleshooting.md)

## 最低版本要求

- Python >= 3.10（测试套件同时覆盖 3.15）
- `rhosocial-activerecord` @ `release/v1.0.0.dev30`（git 固定）
- 一个后端：唯一受支持的是 PostgreSQL，需要 `rhosocial-activerecord-postgres` 及其驱动

## 库的形状

```text
users                      身份（核心）
  │
  ├─ user_infos            可选示例信息表
  │
  └─ user_roles ── roles ── role_permissions ── permissions
```

可选模块补齐凭据、外部身份、组、ReBAC 元组与审计表；
见[身份](../identity/README.md)与[RBAC](../rbac/README.md)。
