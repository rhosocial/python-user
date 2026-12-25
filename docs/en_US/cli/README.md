# `rar-user` CLI

Two-level command grammar, and an FQN-based backend/connection contract:

```text
--backend / --connection  flags
RHOSOCIAL_USER_BACKEND / RHOSOCIAL_USER_CONNECTION  environment variables
```

Example:

```bash
export RHOSOCIAL_USER_CONNECTION=myapp.connections.prod_db
```

`RHOSOCIAL_USER_CONNECTION` is the practical form for PostgreSQL: the backend derives
from the config's module, and the CLI never invents host credentials.

Every name is `<BRAND>_USER_<FIELD>` (`<BRAND>` from `APP_BRAND`, default `RHOSOCIAL`).
The pre-brand `USER_BACKEND` / `USER_CONNECTION` names are accepted as aliases for one
release.

## Deployment

```bash
rar-user schema show                  # registered tables, grouped by domain
rar-user init --skip-existing         # idempotent create + default RBAC seed
```

`init` refuses to run without `--skip-existing` (tables may already exist;
the flag makes re-runs explicit). It seeds the preset roles/permissions
idempotently; `--no-seed` creates the tables only, leaving the definitions
empty for a custom policy.

## Users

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

`user create` inserts the identity row and the profile row in one transaction;
`--password` additionally provisions a credential, so `--username` + `--password`
is enough to make a login. The login name is the username, never the numeric id;
`--email` is optional (defaults to `<username>@users.local`).

## Roles and permissions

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

## Decisions

```bash
rar-user check --user 1 --action read --resource doc [--instance 42] [--explain]
rar-user matrix
```

`--explain` prints the roles and permissions that produced the decision.
`matrix` prints user→role and role→permission assignments.

## What the CLI registers

The application CLI (`rhosocial.user_app.cli`) imports: `identity` (users),
the library profile (`identity.profile` -> `user_infos`, re-exported by
`rhosocial.user_app.profile`), `identity.password`,
`identity.federation`, `identity.token`, `rbac` core and the `audit` domain. Optional modules
(`rbac.groups`, `rbac.rebac`, `rbac.audits`) are **not** registered by the
CLI; import them in your application before calling `create_all()` if you
need their tables.
