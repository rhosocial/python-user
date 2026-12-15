// src/rhosocial/user_app/static/app.js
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
