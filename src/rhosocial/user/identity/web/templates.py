# src/rhosocial/user/identity/web/templates.py
"""Where the login page's Jinja environments come from.

The page itself ships with this package (``templates/login.html``) and extends
the **host application's** base shell, so it inherits the host's top bar,
language switcher, menus and stylesheet links instead of growing a second shell
of its own.  Three sources are accepted, because hosts differ in how they
translate their shells:

``Jinja2Templates``
    One environment for every locale.  Right for a single-language host.
``Path`` / ``str``
    A directory of host templates; one environment per locale is built from
    ``[library, host]``, so the page and the host's shell resolve together.
``callable``
    ``locale -> Jinja2Templates``.  The shipped application uses this: it keeps
    one environment per locale so two readers asking for different languages
    never race on one ``gettext`` installation.  The surface asks for the
    environment of the locale it decided on and never installs translations
    into it.

In every case the library's own template directory is added to the loader, and
it is searched **first**: the surface guarantees that the page the applications
mount is this page.  A host that needs a different form block customizes its
own base shell; it does not shadow the library's ``login.html``.

Jinja2 is imported inside the methods that need it, so the module — and the
surface's public import path — stays importable without the web extra.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .locale import LocalLoginLocale

#: The template this package ships.
TEMPLATE_NAME = "login.html"

#: Where the package keeps it.
LIBRARY_TEMPLATE_DIRECTORY = Path(__file__).resolve().parent / "templates"


class LocalLoginTemplates:
    """The per-locale Jinja environments the login page renders in."""

    def __init__(self, source: Any, *, library_directory: Optional[Path] = None) -> None:
        self._directory = (
            Path(library_directory) if library_directory is not None else LIBRARY_TEMPLATE_DIRECTORY
        )
        self._factory: Optional[Callable[[str], Any]] = None
        self._host_directory: Optional[Path] = None
        self._single: Optional[Any] = None
        if isinstance(source, (str, Path)):
            self._host_directory = Path(source)
        elif callable(source):
            self._factory = source
        else:
            self._single = source
        self._built: Dict[str, Any] = {}

    def for_locale(self, locale: str) -> Any:
        """The ``Jinja2Templates`` the page is rendered in for *locale*."""
        if self._single is not None:
            return self._with_library(self._single)
        if self._factory is not None:
            return self._with_library(self._factory(locale))
        existing = self._built.get(locale)
        if existing is not None:
            return existing
        from fastapi.templating import Jinja2Templates

        template_set = Jinja2Templates(
            directory=[str(self._directory), str(self._host_directory)]
        )
        template_set.env.globals.setdefault("text_direction", LocalLoginLocale.direction)
        self._built[locale] = template_set
        return template_set

    def _with_library(self, template_set: Any) -> Any:
        """Add this package's template directory ahead of the host's loader."""
        environment = template_set.env
        if getattr(environment, "_rhosocial_login_templates", False):
            return template_set
        from jinja2 import ChoiceLoader, FileSystemLoader

        loaders = []
        if isinstance(environment.loader, ChoiceLoader):
            loaders.extend(environment.loader.loaders)
        elif environment.loader is not None:
            loaders.append(environment.loader)
        loaders.insert(0, FileSystemLoader(str(self._directory)))
        environment.loader = ChoiceLoader(loaders)
        environment.globals.setdefault("text_direction", LocalLoginLocale.direction)
        environment._rhosocial_login_templates = True  # noqa: SLF001 - a one-time marker
        return template_set


__all__ = [
    "LIBRARY_TEMPLATE_DIRECTORY",
    "LocalLoginTemplates",
    "TEMPLATE_NAME",
]
