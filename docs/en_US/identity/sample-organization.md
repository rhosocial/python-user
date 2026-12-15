# Sample organisation

The reference application ships an optional demo dataset so the management
pages and the RBAC graph are not empty on first inspection. It is **not**
created automatically; run it explicitly after the tables exist:

```bash
rar-user sample seed
```

The command is idempotent: existing users, groups, memberships, role
assignments and relation tuples are left alone. It also seeds the default
roles first, so `rar-user init --skip-existing` followed by `sample seed` is
enough for a fresh database.

## Groups

```mermaid
flowchart TD
    platform[platform] --> engineering[engineering]
    engineering --> contractors[contractors]
    identity[identity]
    support[support]
    finance[finance]
    security[security]
```

| Group | Inherited role | Purpose |
|---|---|---|
| `platform` | `user` | platform operations; its lead holds `group_admin` explicitly |
| `engineering` | `user` | engineers, nested under platform |
| `contractors` | `user` | external staff, nested under engineering |
| `identity` | `identity_admin` | identity operators |
| `support` | `user` | support desk; its lead holds `group_admin` explicitly |
| `finance` | `user` | finance operators |
| `security` | `auditor` | read-only security oversight |

## People

| User | Roles | Groups | What it demonstrates |
|---|---|---|---|
| `root` | `super_admin` | — | global wildcard |
| `identity.admin` | `identity_admin` | `identity` | domain administrator with a group role |
| `platform.lead` | `group_admin` | `platform` | scoped group administrator |
| `support.lead` | `group_admin` | `support` | scoped group administrator |
| `support.agent` | — | `support` | role inherited from the group |
| `finance.operator` | — | `finance` | role inherited from the group |
| `security.auditor` | `auditor` | `security` | read-only auditor |
| `alice` | — | `engineering` | ordinary user |
| `bob` | — | `engineering` | ordinary user |
| `contractor` | — | `contractors` | nested-group inheritance |

## Registered contact and social data

Every sample user has a phone in `app_user_contacts`; five are verified and
`support.agent` deliberately has an unverified number. `root` and `alice` also
have a national ID and an address in `app_user_sensitive`, which the account
page renders masked. Four social handles are registered in
`app_user_social_accounts` (GitHub, WeChat, Microsoft, Google); they are
labels for future binding and never authenticate anyone.

## Why domain administrators are two rows, not one

`group_admin` is a capability, not a scope. The sample grants the role to the
lead and adds one relation tuple per group:

```text
group:<platform-id>#admin@user:<platform-lead-id>
group:<support-id>#admin@user:<support-lead-id>
```

A decision site checks both: the role says *what* the user may do, the tuple
says *where*. The `platform.lead` can administer `platform` and cannot
administer `support`.

## Connecting them to Keycloak

The sample users are local identities. Keycloak still owns credentials, MFA
and sessions, so a user can sign in only after the provider subject is linked:

```bash
rar-user user link --id <local-user-id> --provider keycloak --subject <sub>
```

This explicit operator binding is the safe path; JIT login only reuses an
existing account when that link exists or the provider asserts a verified
email.
