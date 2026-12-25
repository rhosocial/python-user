# Keycloak integration — standard operating procedure

This procedure brings up the reference application against the sample
organisation and verifies a real Keycloak login end to end. It is written for
local development; production adds TLS, a secret manager and change control.

Placeholders: `<local-host>` is one hostname shared by the app and Keycloak,
`<app-port>` and `<auth-port>` are their ports, and `<local-db-scenario>` is the
named connection that points at the development PostgreSQL instance.

## 1. Prepare the database

Use the fixed development database, not a second one:

```powershell
$env:PYTHONPATH='src;tests'
$env:RHOSOCIAL_USER_CONNECTION='<local-db-scenario>'
$env:RHOSOCIAL_USER_BACKEND='rhosocial.activerecord.backend.impl.postgres'

rar-user init --skip-existing
rar-user sample seed
```

`init` creates every registered table (including `user_infos` and
`app_user_preferences`) and seeds the default roles. `sample seed` is
idempotent; run it again and every count must be zero.

Expected sample size: 10 users, 7 groups, 9 memberships, 2 relation tuples,
10 contacts, 2 sensitive profiles and 4 registered social accounts.

## 2. Prepare Keycloak

The realm is `rhosocial`. The application uses a **public** client named
`user_app` with standard flow and PKCE:

| Setting | Value |
|---|---|
| Client authentication | off (public) |
| Standard flow | on |
| Direct access grants | off |
| Valid redirect URI | `http://<local-host>:<app-port>/auth/callback` |
| Web origins | `http://<local-host>:<app-port>` |
| Scopes | `openid profile email` |

The `email` scope must emit `email` and `email_verified`. The application
trusts `email_verified=true` only; it never infers verification from the
address.

Phone sign-in uses the same rule: enable a `phone` client scope that emits
`phone_number` and `phone_number_verified`, then the first login may match an
existing `app_user_contacts` row. Without that scope, the phone remains a
registered contact for future use; the development realm currently ships no
`phone` scope, so email remains the automatic identifier there.

The browser session uses the access token for sibling resource servers. It
lives 300 seconds in this realm; `/auth/continue?next=<url>` refreshes it from
the stored refresh token and returns to a trusted-host target. Point the
tracker's `RHOSOCIAL_GHAT_LOGIN_URL` at this endpoint.

When an account is disabled or re-enabled, configure a confidential Keycloak
service account with `manage-users` and set `RHOSOCIAL_USER_KEYCLOAK_ADMIN_*`. The
application then sets `enabled` and revokes the user's Keycloak sessions before
changing the local status. Create a confidential client (for example
`user-app-admin`) with service accounts enabled and assign its service account
the realm-management roles `manage-users` and `view-users`. If Keycloak refuses, the local change fails; a local
`status=disabled` alone cannot revoke an already-issued access token.

Both names must be the same host. Cookies are host-scoped, so starting at
`localhost` and being redirected to another hostname loses the OIDC flow
cookie and produces `auth.state_invalid`.

## 3. Start the application

```powershell
$env:PYTHONPATH='src;tests'
$env:RHOSOCIAL_USER_CONNECTION='<local-db-scenario>'
$env:RHOSOCIAL_USER_OIDC_ISSUER='http://<local-host>:<auth-port>/realms/rhosocial'
$env:RHOSOCIAL_USER_OIDC_CLIENT_ID='user_app'
$env:RHOSOCIAL_USER_OIDC_REDIRECT_URI='http://<local-host>:<app-port>/auth/callback'
$env:RHOSOCIAL_USER_SESSION_SECRET='<at least 32 random bytes>'
$env:RHOSOCIAL_USER_SESSION_SECURE='false'          # local HTTP only
$env:RHOSOCIAL_USER_PUBLIC_URL='http://<local-host>:<app-port>'
$env:RHOSOCIAL_USER_STATIC_BEARER='<operator token>'
$env:RHOSOCIAL_USER_APP_HOST='::'                   # Windows: listen on IPv4 and IPv6
$env:RHOSOCIAL_USER_APP_PORT='<app-port>'
python -c "from rhosocial.user_app.web import run; run()"
```

Use `rhosocial.user_app.web.run`, not bare `uvicorn`: on Windows the async
PostgreSQL driver refuses the default Proactor loop, and `run` installs a
Selector loop.

Every name above is `<BRAND>_USER_<FIELD>` (`<BRAND>` from `APP_BRAND`, default
`RHOSOCIAL`); the pre-brand `USER_*` names are accepted as aliases for one release.

## 4. Create the test identities

In the Keycloak Admin Console create users in the `rhosocial` realm. Mark the
email verified and set a password (temporary passwords are fine for a manual
check):

| Keycloak username | E-mail | Local sample account |
|---|---|---|
| `demo.root` | `root@example.io` | `root` (super administrator) |
| `demo.platform-lead` | `platform.lead@example.io` | `platform.lead` (scoped admin) |
| `demo.alice` | `alice@example.io` | `alice` (ordinary user) |
| `demo.support-agent` | `support.agent@example.io` | `support.agent` (ordinary user) |

On first login the application resolves the local account by verified e-mail
and records the external identity. When the e-mail cannot be trusted, bind
explicitly instead:

```bash
rar-user user link --id <local-user-id> --provider keycloak --subject <sub>
```

Do **not** link an account through an unverified address.

## 5. Acceptance checks

| Check | Expected |
|---|---|
| Sign in as `demo.root` | dashboard shows the Keycloak subject and `root@example.io` |
| Account page | linked identity `keycloak / <sub>` is listed |
| Phone field | the sample phone is shown; `verified` appears only for verified rows |
| Identity details | national ID is masked; address is shown only to its owner |
| Social accounts | the sample handles are listed as `registered`, not as login links |
| Register a social handle | the account page stores it; an unknown provider returns 400 |
| `/admin/users` as root | 10 sample users |
| `/admin/groups` as root | 7 groups, including nested `platform → engineering → contractors` |
| Sign in as `demo.alice` | dashboard works; `/admin/users` returns 403 with `permission.missing` |
| Sign in as `demo.platform-lead` | platform scope is administered; support scope is not |
| Save preferences | values are stored as `zh_CN`, `Asia/Shanghai`, `CNY`; the locale cookie changes |
| Sign out | signed-out page; sign-in again shows the Keycloak form, not an automatic SSO login |

The super administrator sees everything because `super_admin` holds `*:*`.
Domain administrators hold `group_admin` plus a relation tuple
`group:<id>#admin@user:<id>`; the role grants the capability, the tuple grants
the scope. Token roles are never trusted — every request re-reads the local
RBAC graph.

## 6. Tracker hand-off

The tracker's web listener is a resource server on the same host. Start it with:

```bash
RHOSOCIAL_GHAT_IDENTITY_OAUTH_ISSUER=http://<local-host>:<auth-port>/realms/rhosocial
RHOSOCIAL_GHAT_IDENTITY_OAUTH_AUDIENCE=ghat
RHOSOCIAL_GHAT_LOGIN_URL=http://<local-host>:<app-port>/auth/continue
```

An anonymous tracker request is redirected to `/auth/continue` with a `next`
target. The user app refreshes `RHOSOCIAL_ACCESS` (or starts login), then returns
to the tracker. The tracker resolves `(iss, sub)` into its own `ghat_users` row.

The capture console needs the `ghat.admin:admin` scope or the Keycloak realm
role `service-admin`. Assign `service-admin` to the operator; the user app's
local RBAC does not grant tracker permissions.

For an immediate tracker-local deny without waiting for the access token to
expire, run:

```bash
rhosocial-github-actions-tracker user disable --issuer <iss> --subject <sub>
```

This writes `ghat_users.disabled_at`; `user enable` clears it. The Keycloak
disable remains the authoritative account action.

Expected: root reaches `/admin/capture`, alice gets 403, and a tracker tab left
open past the access-token lifetime goes through `/auth/continue` instead of
silently becoming anonymous.

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Browser shows 502 on `<local-host>`, `localhost` works | app listens on IPv4 only while the proxy reaches IPv6 | set `RHOSOCIAL_USER_APP_HOST=::` |
| `auth.state_invalid` after Keycloak | started on a different host than the redirect URI | use one hostname from the first request |
| 500 `No backend configured` | an application model is missing from `ASYNC_MODELS` | add it to `rhosocial/user_app/bootstrap.py`; a test guards the preference model |
| `/admin/users` 403 for a regular user | the group tree grants an administrator role | inspect `group_roles` and `user_roles`; regular groups should carry `user` |
| Keycloak asks “Do you want to log out?” | end-session was called without an ID token hint | expected; confirming ends the SSO session |
| Login immediately returns to the app after logout | Keycloak SSO session is still active | complete the Keycloak logout confirmation, then sign in again |
| SQL warnings about unconstrained key columns | diagnostic only | no action for correctness |

## 8. Security and rollback

- Keycloak owns credentials, MFA and sessions. Do not create local password
  rows for these accounts.
- Never accept roles from the token as authorization; local RBAC is the source
  of truth and revocation is immediate.
- `sample seed` is development data. Do not run it against production.
- To reset a development database, restore its backup or drop the schema and
  rerun `rar-user init --skip-existing` followed by `rar-user sample seed`.
- Record realm/client/redirect changes in the realm configuration file so a
  replay reproduces them; keep real hostnames and passwords in untracked local
  configuration only.
