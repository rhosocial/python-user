# rhosocial Keycloak theme

A Keycloak theme for the platform's single OAuth 2.1 / OIDC issuer. It brands
the login pages and the transactional emails. It does not change
authentication logic, and it ships no JavaScript, web fonts or external
assets.

Scaffolded against **Keycloak 26.8.2** (`quay.io/keycloak/keycloak:26.8.2`),
the version running as `rhosocial-keycloak`. Adding this theme changed no
Keycloak configuration: enabling it is a deployment step (see
[Deploy](#deploy)).

## Where it lives, and why

`python-user/keycloak/` is deployment material for the identity stack that
`user_app` is an OIDC client of. It is deliberately outside the Python
packages:

- not under `apps/` — it is not part of the `rhosocial-user-app` distribution
  and must not be installed into a virtual environment;
- not under `src/` — it is not library code;
- next to them, so the login theme and the application's UI contract
  (`UI_CONTRACT.md`) are reviewed in the same repository.

The Keycloak deployment itself (compose, realm JSON) lives in
`python-agentplane/deploy/keycloak/`; this directory only provides the theme
that deployment mounts.

## Tree

```
python-user/keycloak/
├── README.md
└── themes/
    └── rhosocial/                        # theme name: rhosocial
        ├── login/
        │   ├── theme.properties          # parent=keycloak.v2
        │   ├── login.ftl                 # overridden
        │   ├── footer.ftl                # overridden
        │   ├── messages/
        │   │   ├── messages_en.properties
        │   │   ├── messages_zh_Hans.properties
        │   │   ├── messages_ar.properties
        │   │   ├── messages_fr.properties
        │   │   ├── messages_ru.properties
        │   │   └── messages_es.properties
        │   └── resources/
        │       └── css/
        │           └── rhosocial.css
        └── email/
            ├── theme.properties          # parent=keycloak
            ├── html/
            │   ├── template.ftl          # branded shell
            │   ├── email-verification.ftl
            │   ├── password-reset.ftl
            │   ├── email-update-confirmation.ftl
            │   └── executeActions.ftl
            └── text/
                ├── email-verification.ftl
                ├── password-reset.ftl
                ├── email-update-confirmation.ftl
                └── executeActions.ftl
```

## Pinned baseline

The parent is the theme JAR inside the 26.8.2 image
(`org.keycloak.keycloak-themes-26.8.2.jar`). Overridden files were copied from
that JAR, never from `base`, and never from a different Keycloak version.
SHA-256 of the parent files this theme is derived from:

| Parent file | SHA-256 |
|---|---|
| `keycloak.v2/login/login.ftl` | `c9ec5c28a14aa30f0d6887044f431c2c04cbe1ad7732c1bf4a1c3c89250efe31` |
| `keycloak.v2/login/template.ftl` | `6221a3176c73a3fd67abc97076deb9cef112378ce157735a78bd865800315b37` |
| `keycloak.v2/login/footer.ftl` | `3e81a9f78b2c15268b29e1f3a18ada54304c0d46fc7337bf966fdcb30a9b862e` |
| `base/email/html/template.ftl` | `1e2a39459aa8211afadfba39db4ee4aad38ab8624c53a39fe1500f076f5df1d8` |
| `base/email/html/email-verification.ftl` | `4fdb1a4fd413ef724eb9dcfe8802da47a56efd6b28fcd236b8d2ca1983bb8998` |
| `base/email/html/password-reset.ftl` | `4a327c93a1b3ce126bd8a01906df21af3c099e2fafd712eb2b9bfbe9d8565655` |
| `base/email/html/email-update-confirmation.ftl` | `c80241e398a91956387be47dae8088f1b9ff51a7143a739ffaeca9f996ebb104` |
| `base/email/html/executeActions.ftl` | `058c0f9c5fa224e1290d44fae0768b898e8acd6804f3ae086259be7242bff396` |

Copied parent lines keep upstream formatting, so the `executeActions`
assignment stays over 100 columns; authored files stay within the project
limit.

## Overridden vs inherited

Login theme, parent `keycloak.v2` (which itself has `parent=base`):

| File | Status | Notes |
|---|---|---|
| `theme.properties` | own | parent, import, `styles`, `locales` |
| `login.ftl` | **overridden** | 26.8.2 copy; adds one tagline `<p>`; form byte-identical in structure |
| `footer.ftl` | **overridden** | the parent macro is empty, so this is additive |
| `resources/css/rhosocial.css` | own | loaded after the parent `css/styles.css` |
| `messages/messages_*.properties` | own | only brand keys; everything else falls through per key |
| `template.ftl` | inherited | shell, language switcher, dark-mode class, message alerts |
| `login-otp.ftl`, `login-config-totp.ftl`, `login-reset-otp.ftl` | inherited | OTP |
| `webauthn-authenticate.ftl`, `webauthn-register.ftl`, `webauthn-error.ftl` | inherited | WebAuthn |
| `login-reset-password.ftl`, `login-update-password.ftl` | inherited | reset / update |
| `register.ftl`, `register-commons.ftl`, `user-profile-commons.ftl` | inherited | registration |
| `error.ftl` (from `base`), `info` pages, `login-page-expired.ftl` | inherited | errors |
| `terms.ftl` | inherited | terms |
| everything else | inherited | consent, logout confirm, passkeys, recovery codes, ... |

Email theme, parent `keycloak` (which has `parent=base`):

| File | Status | Notes |
|---|---|---|
| `theme.properties` | own | parent only |
| `html/template.ftl` | **overridden** | branded shell with inline styles |
| `html/{email-verification,password-reset,email-update-confirmation,executeActions}.ftl` | **overridden** | pinned 26.8.2 copies; they delegate to our shell |
| `text/{email-verification,password-reset,email-update-confirmation,executeActions}.ftl` | **overridden** | pinned 26.8.2 copies plus a brand signature |
| messages and every other template | inherited | subjects and bodies stay Keycloak's translated bundles |

The Account Console theme is intentionally not provided; the account UI is
`user_app`'s own pages.

## Languages

Our policy names six UN working languages. Keycloak 26.8.2 names its locales
by message-bundle file; Simplified Chinese is `zh_Hans`, not `zh_CN`:

| Policy catalogue | Keycloak 26.8.2 file | Direction |
|---|---|---|
| `en` (source) | `messages_en.properties` | LTR |
| `zh_CN` | `messages_zh_Hans.properties` | LTR |
| `ar` | `messages_ar.properties` | **RTL** |
| `fr` | `messages_fr.properties` | LTR |
| `ru` | `messages_ru.properties` | LTR |
| `es` | `messages_es.properties` | LTR |

The policy maps every `zh*` tag (including `zh-TW`/`zh-Hant`) to the one
Simplified catalogue, and maps `pt`/`gl`/`ca` to `es`, `uk`/`be` to `ru`,
`fa`/`ur` to `ar`. Keycloak does not apply those aliases; it keeps `zh_Hant`
and `pt` separate and falls back to English for `de`, `ja`, and so on. The
theme declares `locales=en,zh-Hans,ar,fr,ru,es`, which limits what the theme
offers, but exact normalization still needs a `LocaleSelectorProvider` (see
the research report, section 5.4). Until then this difference is accepted and
must be measured, not assumed.

The message files are UTF-8, like Keycloak's own, and contain only the brand
keys (`loginTitleHtml`, `loginTitle`, `loginAccountTitle`,
`rhosocialLoginTagline`, `rhosocialFooterTagline`). Every other key falls
through to the parent bundle.

## Deploy

These steps belong to whoever deploys Keycloak. They were **not** executed
here, and they change configuration, so they need the usual maintenance
window and realm replay.

1. Mount the theme read-only. From
   `python-agentplane/deploy/keycloak/docker-compose.yml` the relative path
   back to this directory is `../../../python-user/keycloak/themes/rhosocial`:

   ```yaml
   services:
     keycloak:
       volumes:
         - ../../../python-user/keycloak/themes/rhosocial:/opt/keycloak/themes/rhosocial:ro
   ```

2. Select it in the realm configuration (`realm-rhosocial.json`), not only in
   the Admin Console:

   ```json
   "loginTheme": "rhosocial",
   "emailTheme": "rhosocial",
   "internationalizationEnabled": true,
   "supportedLocales": ["en", "zh-Hans", "ar", "fr", "ru", "es"]
   ```

   `accountTheme` is deliberately unchanged. Realm changes replay with
   "Admin deletes the realm, container restarts, `--import-realm` runs";
   `--import-realm` skips an existing realm.

3. For development, disable the theme cache so template edits are picked up
   without rebuilding (`--spi-theme--cache-themes=false`, or
   `KC_SPI_THEME_CACHE_THEMES=false`). Production keeps the cache and needs a
   restart after a theme change.

4. Optional: instead of a directory mount, package the theme as a JAR and put
   it in `/opt/keycloak/providers/`. The archive root holds
   `META-INF/keycloak-themes.json` and the theme under `theme/rhosocial/`:

   ```json
   {
     "themes": [{ "name": "rhosocial", "types": ["login", "email"] }]
   }
   ```

   ```powershell
   # From python-user/keycloak/
   jar cf rhosocial-theme.jar META-INF theme
   ```

   The directory must be laid out as `theme/rhosocial/{login,email}/...` for
   that command, so stage it first (or use a build directory).

## Styles and design tokens

`rhosocial.css` mirrors the tokens of
`apps/user_app/src/rhosocial/user_app/static/app.css` (`--bg`, `--surface`,
`--text`, `--muted`, `--border`, `--accent`, `--radius`, `--font`, and their
dark values). The file then maps them onto PatternFly 5's `--pf-v5-*`
variables used by `keycloak.v2`, and adds a small number of component rules.

`theme.properties` sets `styles=css/styles.css css/rhosocial.css`: the first
file is the parent theme's stylesheet, resolved through theme inheritance,
and ours loads second so equal-specificity rules win. There is no CDN, no web
font and no script. Dark mode is the `pf-v5-theme-dark` class that
`keycloak.v2` toggles on `<html>`; the logo slot is a text wordmark styled by
CSS until a real mark exists.

## Form-contract test

The research report's main theme risk is that an overridden template silently
drops a hidden field, the form action or a CSRF input and breaks a flow. The
guard should compare our template with the pinned parent:

1. **Static check (CI, no server).** For every overridden login template,
   extract from both the parent file and ours: each `<form>`'s `action` and
   `method`, every `name="..."` on `input`/`select`/`textarea`/`button`, and
   the submit button names. Compare them as multisets. Cosmetic markup,
   classes and wrappers may differ; names and actions may not. For
   `login.ftl` the expected set includes `username`, `password`,
   `rememberMe` (conditionally), `credentialId`, and the form action
   `${url.loginAction}` with `method="post"`.
2. **Live check (deployment).** Render the same flow twice on the same
   Keycloak, once with `loginTheme=keycloak.v2` and once with
   `loginTheme=rhosocial`; normalize CSRF and execution token values; compare
   the per-page contract for login, OTP, WebAuthn, reset, register, error and
   terms.
3. **Email check.** Assert that every `${msg(...)}` call in our email copies
   keeps the parent's argument count and order, and that each text template
   still starts with the same `output_format` declaration.

## Must be verified on the real 26.8.2 deployment

- [ ] The theme is found and selected: `loginTheme` / `emailTheme` effective.
- [ ] The parent stylesheet resolves through inheritance
      (`css/styles.css` served under the `rhosocial` theme path) and the page
      keeps PatternFly layout.
- [ ] The six locales render, the language switcher lists them, and the
      resolution of `zh-CN`, `zh-TW`, `pt-BR`, `uk-UA`, `de-DE` is recorded.
- [ ] Arabic pages emit `dir="rtl"` and the layout is not mirrored wrong.
- [ ] Light and dark palettes, 360 px width, 200% zoom, keyboard focus and
      WCAG AA contrast.
- [ ] Login, OTP, WebAuthn, passkey, reset, register, consent, error, terms,
      logout-confirm pages render without FreeMarker errors and submit.
- [ ] Emails render in Outlook, Gmail and Apple Mail; links point at
      Keycloak and work; subjects stay translated.
- [ ] CSP and security headers do not block the theme assets.
- [ ] Theme cache on/off behaviour is understood before production use.

## Upgrading Keycloak

1. Extract the new theme JAR and diff each overridden file against the
   version recorded above.
2. Re-copy the parent file before re-applying our small delta; never merge by
   hand from memory.
3. Recompute the hashes in this README.
4. Re-run the form-contract checks and the deployment checklist. Upgrade the
   theme in the same maintenance window as Keycloak.
