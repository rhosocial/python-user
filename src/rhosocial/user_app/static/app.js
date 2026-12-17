// src/rhosocial/user_app/static/app.js
// Progressive enhancement for the shell. Everything here is optional: pages
// render and the forms work without JavaScript, which is why the CSP can keep
// script-src at 'self' (no inline handlers, no inline blocks).

// The language switcher is an ordinary <select>; a choice navigates to the
// locale route that sets the preference cookie. Native change events are used
// so keyboard selection behaves the same as a mouse selection.
document.addEventListener("change", (event) => {
  const select =
    event.target && event.target.closest && event.target.closest("[data-locale-switch]");
  if (!select || !select.value) {
    return;
  }
  window.location.assign(select.value);
});

// Close the account menu on an outside click or Escape. Native <details>
// supplies the toggle and keyboard semantics; this only adds the dismissal
// behavior users expect from a menu.

document.addEventListener("click", (event) => {
  document.querySelectorAll("details.menu[open]").forEach((menu) => {
    if (!menu.contains(event.target)) {
      menu.open = false;
    }
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") {
    return;
  }
  document.querySelectorAll("details.menu[open]").forEach((menu) => {
    menu.open = false;
    const summary = menu.querySelector("summary");
    if (summary) {
      summary.focus();
    }
  });
});
