# `rar-user` 命令行

两级命令文法，以及基于 FQN 的后端/连接契约：

```text
--backend / --connection  参数
RHOSOCIAL_USER_BACKEND / RHOSOCIAL_USER_CONNECTION  环境变量
```

示例：

```bash
export RHOSOCIAL_USER_CONNECTION=myapp.connections.prod_db
```

对 PostgreSQL 来说 `RHOSOCIAL_USER_CONNECTION` 是实际用法：后端由连接配置的模块推导，
CLI 不会凭空生成主机与凭据。

变量名统一为 `<BRAND>_USER_<FIELD>`（`<BRAND>` 取自 `APP_BRAND`，默认 `RHOSOCIAL`）。
无品牌前缀的 `USER_BACKEND` / `USER_CONNECTION` 在本次发布仍作为别名接受。

## 部署

```bash
rar-user schema show                  # 已注册表清单（按域分组）
rar-user init --skip-existing         # 幂等建表 + 默认 RBAC 种子
```

`init` 不带 `--skip-existing` 会拒绝执行（表可能已存在，flag 让重复运行显式化）。
它幂等地种入预设角色/权限；`--no-seed` 只建表、不种定义，便于自定义策略。

## 用户

```bash
rar-user user create --username alice --password secret [--email a@x.io] [--display-name Alice]
rar-user user list
rar-user user show --id 1
rar-user user activate --id 1
rar-user user deactivate --id 1
rar-user user set-password --id 1 --password new-secret
rar-user user link --id 1 --provider github --subject alice-gh
rar-user user unlink --id 1 --provider github --subject alice-gh
rar-user user identities --id 1
```

`user create` 在一个事务里插入身份行与信息行；`--password` 会额外写入凭据，因此
`--username` + `--password` 就足以建立可登录账号。登录名就是 username，永远不是数字 id；
`--email` 可选（默认 `<username>@users.local`）。

## 角色与权限

```bash
rar-user role create --name admin [--description "..."]
rar-user role list
rar-user role assign --user 1 --role 1
rar-user role revoke --user 1 --role 1

rar-user permission grant --role 1 --resource doc --action read \
    [--instance 42] [--effect allow|deny] [--condition "status==draft"] [--name ...]
rar-user permission list
rar-user permission revoke --role 1 --resource doc --action read
```

## 判定

```bash
rar-user check --user 1 --action read --resource doc [--instance 42] [--explain]
rar-user matrix
```

`--explain` 会打印产生该判定的角色与权限；`matrix` 打印用户→角色、角色→权限。

## CLI 会注册哪些表

应用 CLI（`rhosocial.user_app.cli`）会 import：`identity`（users）、
库的可选信息表（`identity.profile` → `user_infos`，由 `rhosocial.user_app.profile`
重新导出）、`identity.password`、`identity.federation`、`identity.token`、
`rbac` 核心与 `audit` 域。可选模块（`rbac.groups`、`rbac.rebac`、`rbac.audits`）
**不会**被 CLI 注册；需要它们的表时，请在应用中 import 后再调用 `create_all()`。
