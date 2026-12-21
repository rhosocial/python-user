# UI interaction contract (draft)

Status: **draft**. The first implementation is `rhosocial.user.app.local` (python-user).
The second implementation will be the GitHub Actions tracker. This file is not a
package yet; it is the contract the two implementations are measured against.

When both implementations agree and the deviations are settled, the contract and
its templates move to a neutral package (`rhosocial-webui`). Until then, each
application owns its own copy.

## 1. Scope

This contract covers the parts every rhosocial web surface should share:

- the shell (brand, navigation, account menu, page header, content, footer);
- the component vocabulary and its states;
- read/write interaction rules, including progressive enhancement;
- security semantics that the page must not bypass;
- accessibility and theming expectations;
- the template API another application inherits from.

It does **not** cover business pages, authentication protocol details, a
JavaScript framework, or a build pipeline.

## 2. Principles

1. **Server-rendered first.** Every page works with JavaScript disabled. A form
   is a form, a link is a link.
2. **Progressive enhancement.** HTMX may replace a region, never a whole flow.
   The server remains the source of truth.
3. **No client-side authorization.** Hiding a control is cosmetic. Every write
   is authorized again on the server.
4. **One CSRF token per session.** The token is stable for the life of the
   signed session and rotates at login. Two tabs must not invalidate each other.
5. **Escape at the sink.** Templates auto-escape; application code does not
   pre-escape stored data and never assembles HTML with f-strings.
6. **No CDN, no external assets.** CSS, JavaScript and fonts ship with the
   application. The page must render on an isolated network.
7. **Same host, same session.** Cookies are host-scoped, not port-scoped; every
   surface a browser moves between shares one hostname.

## 3. Shell

| Region | Content | Rules |
|---|---|---|
| Brand | provisional logo mark + wordmark, links to `/` | The mark is a slot; a deployment may replace it with an image. |
| Primary nav | application pages, current page marked | Items come from the application; the shell does not invent routes. |
| Account menu | avatar initial, account label, overview link, sign-out form | Native `<details>/<summary>`; closes on outside click and Escape. |
| Page head | `h1`, optional subtitle, optional actions | One `h1` per page. |
| Content | page-specific cards, tables, forms | Width and spacing come from the shell. |
| Footer | product name, short description, session context | Always present, including anonymous pages. |

Anonymous pages (login errors, signed-out page) render the shell without the
navigation and account menu.

The base template receives these context keys:

- `title` — page title (also used in `<title>`);
- `actor` — the local user row, or `None` for anonymous pages;
- `account` — the decoded session payload (`sub`, `name`, `email`, `csrf`);
- `section` — the active nav item (`home`, `users`, `groups`, `roles`, `audits`);
- `csrf_field`, `token` — present on authenticated pages (see §6).

## 4. Components and states

| Component | Contract |
|---|---|
| Table | Header row, right-aligned actions column, horizontal scroll wrapper, empty state inside the same region. |
| Search toolbar | A real `GET` form; the input may also issue an HTMX `GET` with a 300 ms debounce. The URL reflects the query. |
| Form | Labelled fields, explicit submit button, CSRF hidden field, server-side validation. Errors return a page, not a JSON blob. |
| Button | One primary action per form; destructive actions use the danger variant. |
| Badge | Text plus a semantic variant (`ok`, `danger`, `muted`); never color alone. |
| Empty state | Explains why the region is empty and, where useful, the next action. |
| Error page | Same shell, status code preserved, message escaped; `403` names the missing permission. |
| Flash | Success or failure after a redirect; one message, dismissible, never contains raw HTML. |
| Pagination | Server-side; the URL is shareable and the back button works. |

Required states for data regions: **loading**, **empty**, **error**, **forbidden**
and **not found**. A region never renders a blank box without an explanation.

On narrow screens, a small table may collapse into labelled rows; a data table
that cannot fit keeps a readable minimum width and scrolls inside its wrapper.

## 5. Read/write interaction

- `GET` reads; `POST` writes. A state change is never a `GET`, including sign-out.
- Writes use **POST → redirect → GET**; the redirect target shows the result or
  a flash message.
- HTMX rules:
  - the server returns a fragment only when `HX-Request: true`;
  - a fragment is a complete region with its own empty/error state;
  - `hx-push-url="true"` for search and filters, so the URL remains canonical;
  - `hx-target` points at a stable element id;
  - failures fall back to a normal navigation (no dead end);
  - no `hx-on`, `hx-vars` or eval-dependent features.
- The account menu is the only custom script in the shell (outside click and
  Escape). It is external, deferred and framework-free.

## 6. Security semantics

- **CSRF**: double-submit cookie. The token lives in the signed session, is
  rendered into every authenticated form, and is compared to the cookie on every
  write. Login rotates it.
- **Sign-out**: `POST /auth/logout` only; `GET` returns `405`. Clear the local
  session and access cookies before leaving for the provider's end-session
  endpoint.
- **Output encoding**: Jinja auto-escape for HTML text and quoted attributes.
  No `|safe`, no `Markup`, no f-string HTML.
- **URLs**: user-controlled URLs are encoded and scheme-checked (`http`,
  `https`, or a site-relative path). User-controlled ids go into paths only when
  they are integers.
- **Cookies**: session and access cookies are `HttpOnly`, `SameSite=Lax`, and
  `Secure` outside local development. The CSRF cookie is deliberately readable.
- **Headers**: `X-Content-Type-Options: nosniff`, a referrer policy, and a CSP
  that allows only same-origin scripts. A CSP is defence in depth, not a
  replacement for encoding.
- **No secrets in HTML**: tokens, passwords and provider secrets never reach a
  template context.

## 7. Accessibility

- Landmarks: `header`, `nav`, `main`, `footer`; a skip link to `#main`.
- One `h1`; headings descend without skipping levels.
- Every input has a label; errors are associated with the field.
- Focus is visible; the menu returns focus to its trigger when closed.
- The menu is usable with the keyboard alone (native `<details>`).
- Contrast meets WCAG AA in both light and dark schemes.
- Motion is limited to short transitions and respects `prefers-reduced-motion`.

## 8. Theming and layout

- One stylesheet, CSS custom properties for colour, spacing, radius and shadow.
- Light and dark schemes via `prefers-color-scheme`.
- System font stack; no web-font download.
- Content width around 72rem; breakpoint at 640px for the shell and forms.
- On wide or foldable screens, **prefer one column or two symmetric columns**.
  This is design guidance, not a per-page mandate: data tables, stat tiles,
  dashboards and other intentionally dense regions may use another arrangement.
  The default content grids (`grid--two`, forms and link grids) implement the
  preference and a page can override them.
- On a dual-screen device (`horizontal-viewport-segments: 2`), a two-column
  layout should align with the segments and avoid straddling the hinge. A page
  that intentionally chooses another arrangement remains free to do so.
- The footer sits at the bottom of short pages (`body` is a flex column).

## 9. Template API

The shared base exposes these blocks:

```
title      # <title> text
subtitle   # under the h1
actions    # top-right page actions
content    # page body
```

The shared macros cover: CSRF hidden field, status badge, decision badge and a
chip list.

Applications load templates with their own directory first and the shared
directory second (`ChoiceLoader`), so an application may override one template
without forking the rest. Static assets are mounted by the application at
`/static`; the shared package only provides directories and a version.

## 10. Internationalisation

- Supported locales are the six UN working languages: `en` (source), `zh_CN`,
  `ar`, `fr`, `ru` and `es`. Add no others without an explicit decision.
- Chinese is delivered as modern Standard Chinese in Simplified script only:
  `zh`, `zh-CN`, `zh-TW`, `zh-HK`, `zh-Hans*` and `zh-Hant*` all normalise to
  `zh_CN`. No traditional catalogue is shipped, and a traditional tag does not
  fall back to English.
- Other languages match to the nearest supported one: exact primary-subtag
  first (`fr-*` → `fr`, `es-*` → `es`, `ar-*` → `ar`, `ru-*` → `ru`), then an
  explicit alias table (`pt`/`gl`/`ca` → `es`, `uk`/`be` → `ru`, `fa`/`ur` →
  `ar`). Languages with no near relative (`de`, `ja`, …) fall back to `en`.
  The alias table is code, reviewed like any other mapping; no fuzzy guessing.
- Every user-visible string goes through `gettext`/`ngettext`. Do not build
  sentences by concatenation, and keep named placeholders (`%(name)s`).
- A missing translation falls back to the English msgid.
- Locale precedence is the `RHOSOCIAL_LOCALE` cookie, then `Accept-Language`,
  then `en`. The chosen locale sets `<html lang>` and, for Arabic, `<html dir="rtl">`;
  a language switch is a preference change, not an authorization decision, so a
  GET may set the cookie.
- The switcher is a `<select>` in the top bar, not a row of links in the footer:
  a reader in the wrong language needs it before reading the page. Each option
  carries the switch URL, the current locale is the `selected` option, and the
  control keeps an accent border so it stays visible without becoming a second
  navigation row.
- Catalogs live beside the application (`locales/<locale>/LC_MESSAGES/*.po`) and
  load at runtime. A deployment may switch to precompiled `.mo` files later.
  Catalogs are UTF-8; a mojibake `?` is a defect, not a translation.
- Protocol values, permission names, URLs, API fields and log messages are not
  translated; a display label may be mapped separately (for example `active`).
- Shared-shell strings move to the shared UI package with the shell when it is
  extracted; application strings stay with the application.

### Canonical values versus presentation

The backend is i18n-ready, not localised. It stores and returns international
standards and lets the presentation layer turn them into text:

| Data | Backend value | Presentation |
|---|---|---|
| locale | BCP 47 (`zh-CN`) | catalogue name (`zh_CN`), language name |
| timezone | IANA (`Asia/Shanghai`) | offset / local label |
| currency | ISO 4217 (`CNY`) | symbol, placement, grouping |
| instant | RFC 3339 UTC (`2026-12-15T10:00:00Z`) | date/time in the user's zone |
| amount | decimal string + currency | formatted decimal |
| duration | seconds / nanoseconds | localised duration |

Preferences are stored as those standard codes and validated for syntax or an
allowlist; they are not interpreted by the domain. Controllers never call
`strftime` or format money. A missing preference falls back to the browser or to
UTC/English.

### Errors

The backend returns a stable `code` and typed `params`, never a translated
sentence. HTML templates map the code through the catalogue; JSON responses
carry the same code/params and an English diagnostic message only as a fallback.
An unknown failure becomes `common.internal_error` with a short reference; the
exception text is logged, never rendered.

## 11. Known deviations in the second implementation

The tracker is the second implementation. It deliberately differs in these
places, and the differences are not a reason to widen the contract yet:

- **No account menu.** The tracker's web surface has no local login; the
  Keycloak access cookie is the identity, and the user-app owns sign-out.
- **No HTMX yet.** The capture filter is a set of plain links; the page is
  read-mostly, so a fragment round trip would add moving parts without value.
- **No flash.** Writes redirect back to the queue, and the changed row is the
  feedback. A success banner is a future addition.
- **A local copy of the templates and stylesheet.** The tracker does not depend
  on `rhosocial.user.app.local`; the shared copy is vendored until extraction.
- **Framework-rendered completion and error pages stay English.** The tracker
  localises its own view/manage/invalid/forbidden pages; the framework's
  post-submit page still renders with the default environment until the
  framework accepts a locale.

## 12. Adoption checklist

Before a second application adopts the contract:

- [ ] the shell renders anonymous and authenticated pages;
- [ ] every write is POST + CSRF, and GET sign-out returns 405;
- [ ] one session token is shared by every tab;
- [ ] a hostile display name and a hostile search term render as entities;
- [ ] tables and forms have empty, error and forbidden states;
- [ ] the account menu works with the keyboard and without JavaScript;
- [ ] the page is usable at 360px wide;
- [ ] the wide or foldable layout is intentional: one column, two symmetric
      columns, or a documented exception such as a data table or tile dashboard;
- [ ] no inline script, no CDN, no business template inside the shared layer.

The 360px check is manual for now: DevTools device toolbar at 360×800, or a
window dragged to that width. If it becomes a fixed check, use an opt-in
Playwright script against the installed Chrome channel (`channel="chrome"`);
Playwright is not a runtime or default-CI dependency.

## 13. Extraction criteria

Move the implementation to `rhosocial-webui` only when:

1. two applications implement the contract and their pages are in use;
2. the block names and macro signatures have stopped changing;
3. the deviations are written down and accepted;
4. the shared layer has no import of an application, a web framework or an
   authentication library;
5. a versioning owner and a release line exist.
