# tests/test_configuration_shape.py
"""Deployment values are configuration by SHAPE, not by value.

Three structural invariants (see deploy/CONFIGURATION-POLICY.md):

1. One reader: `os.environ` / `os.getenv` appears only in the modules that own
   configuration (settings / config / serve).
2. No default outside settings: a parameter that carries a deployment value
   (cookie, issuer, audience, resource, login/public URL, domain, bind
   host/port, schema, secret, certificate path) may not have a default unless
   it is declared in a settings module.
5. Branded names: a name handed to `os.environ` / `getenv` in a settings module
   is either a literal of the default brand (`RHOSOCIAL_...`) or composed from
   the `APP_BRAND` value, so a deployment that runs under another brand supplies
   `ACME_USER_...` without patching code.

All three are independent of the literal, so a future hardcoded value fails the
guard wherever it appears, whatever it says.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Optional

from rhosocial.user_app.settings import EnvironmentNames

HERE = Path(__file__).resolve().parents[1]
SRC = HERE / "src"
#: The application's own tree: its settings module lives here, not in `src`.
APPS = HERE / "apps" / "user_app" / "src"

#: Modules allowed to read the environment (rule 1).
ENV_READERS = ("config", "settings", "serve", "cli")

#: The one variable a settings module reads unbranded: it composes the rest.
BOOTSTRAP_NAMES = (EnvironmentNames.BRAND_VARIABLE,)

#: Methods that build a name from the brand; a call to one counts as composed.
COMPOSERS = ("key", "legacy", "name")

#: Parameter names that carry a deployment value (rule 2).
VALUE_NAME_PARTS = (
    "cookie",
    "issuer",
    "audience",
    "resource",
    "jwks",
    "login_url",
    "public_url",
    "domain",
    "bind_host",
    "bind_port",
    "schema",
    "secret",
    "cert",
    "samesite",
)


class Module:
    def __init__(self, path: Path, text: str = "") -> None:
        self.path = path
        self.text = text or path.read_text(encoding="utf-8-sig")
        self.tree = ast.parse(self.text)

    @classmethod
    def from_source(cls, text: str, name: str = "settings_example.py") -> "Module":
        """A module assembled in memory, for the guard's own self-check."""
        return cls(Path(name), text)

    @property
    def is_env_reader(self) -> bool:
        return self.path.stem.startswith(ENV_READERS)

    def environment_reads(self) -> list[int]:
        accesses: list[int] = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv"):
                if isinstance(node.value, ast.Name) and node.value.id == "os":
                    accesses.append(node.lineno)
            elif isinstance(node, ast.Name) and node.id == "environ":
                accesses.append(node.lineno)
        return accesses

    def environment_names(self) -> list[tuple[object, int]]:
        """The name argument of every ``os.environ`` / ``os.getenv`` read."""
        found: list[tuple[object, int]] = []
        for node in ast.walk(self.tree):
            name = self._name_argument(node)
            if name is not None:
                found.append((name, node.lineno))
        return found

    @staticmethod
    def _name_argument(node: ast.AST) -> Optional[ast.AST]:
        if isinstance(node, ast.Call) and node.args:
            function = node.func
            if not isinstance(function, ast.Attribute):
                return None
            owner = function.value
            reads_environment = (
                isinstance(owner, ast.Attribute)
                and owner.attr == "environ"
                and function.attr == "get"
            ) or (isinstance(owner, ast.Name) and owner.id == "os")
            return node.args[0] if reads_environment else None
        if isinstance(node, ast.Subscript):
            owner = node.value
            if isinstance(owner, ast.Attribute) and owner.attr == "environ":
                return node.slice
            if isinstance(owner, ast.Name) and owner.id == "environ":
                return node.slice
        return None

    def defaulted_deployment_parameters(self) -> list[tuple[str, int]]:
        found: list[tuple[str, int]] = []
        for node in ast.walk(self.tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            arguments = node.args
            positional = list(arguments.posonlyargs) + list(arguments.args)
            defaults = [None] * (len(positional) - len(arguments.defaults))
            defaults += list(arguments.defaults)
            for parameter, default in zip(positional, defaults):
                if self._carries_a_value(default) and self._is_deployment_value(parameter.arg):
                    found.append((parameter.arg, parameter.lineno))
            for parameter, default in zip(
                arguments.kwonlyargs, arguments.kw_defaults
            ):
                if self._carries_a_value(default) and self._is_deployment_value(parameter.arg):
                    found.append((parameter.arg, parameter.lineno))
        return found

    @staticmethod
    def _carries_a_value(default) -> bool:
        """A default counts when it is a real value, not "unset"."""
        if isinstance(default, ast.Constant):
            return default.value not in (None, "", Ellipsis)
        return default is not None

    @staticmethod
    def _is_deployment_value(name: str) -> bool:
        return any(part in name for part in VALUE_NAME_PARTS)


class EnvironmentName:
    """One name handed to ``os.environ`` / ``getenv``, judged by rule 5.

    Allowed forms: a literal of the default brand (``RHOSOCIAL_...``), the one
    bootstrap variable, an f-string that interpolates the brand, or a call to a
    helper that composes from it (``key()`` / ``legacy()`` / ``name()``).  A
    bare literal of the pre-brand spelling (``USER_SESSION_COOKIE``) is not.
    """

    def __init__(self, node: ast.AST) -> None:
        self._node = node

    def is_allowed(self) -> bool:
        return (
            self._is_brand_literal()
            or self._is_bootstrap()
            or self._is_composed()
            or self._is_composer_call()
        )

    def _is_brand_literal(self) -> bool:
        return (
            isinstance(self._node, ast.Constant)
            and isinstance(self._node.value, str)
            and self._node.value.startswith(f"{EnvironmentNames.DEFAULT_BRAND}_")
        )

    def _is_bootstrap(self) -> bool:
        return (
            isinstance(self._node, ast.Constant)
            and self._node.value in BOOTSTRAP_NAMES
        )

    def _is_composed(self) -> bool:
        if not isinstance(self._node, ast.JoinedStr):
            return False
        return any(
            "brand" in ast.unparse(value.value)
            for value in self._node.values
            if isinstance(value, ast.FormattedValue)
        )

    def _is_composer_call(self) -> bool:
        return (
            isinstance(self._node, ast.Call)
            and isinstance(self._node.func, ast.Attribute)
            and self._node.func.attr in COMPOSERS
        )


class SourceScan:
    def __init__(self, *paths: Path) -> None:
        self._paths = paths or (SRC,)

    def modules(self) -> list[Module]:
        return [
            Module(item)
            for path in self._paths
            for item in path.rglob("*.py")
            if "__pycache__" not in item.parts
        ]


class TestConfigurationShape:
    def test_only_a_settings_module_reads_the_environment(self) -> None:
        offenders = [
            (module.path, module.environment_reads())
            for module in SourceScan().modules()
            if not module.is_env_reader and module.environment_reads()
        ]

        assert offenders == [], f"environment read outside a settings module: {offenders}"

    def test_no_deployment_parameter_has_a_default_outside_settings(self) -> None:
        offenders = [
            (module.path, name, line)
            for module in SourceScan().modules()
            if not module.is_env_reader
            for name, line in module.defaulted_deployment_parameters()
        ]

        assert offenders == [], f"defaulted deployment parameter: {offenders}"


class TestBrandedNames:
    """Rule 5: every variable is ``<BRAND>_<APP>_<FIELD>``."""

    def test_settings_modules_read_branded_names(self) -> None:
        offenders = [
            (str(module.path), ast.unparse(name), line)
            for module in SourceScan(SRC, APPS).modules()
            if module.is_env_reader
            for name, line in module.environment_names()
            if not EnvironmentName(name).is_allowed()
        ]

        assert offenders == [], f"unbranded environment name: {offenders}"

    def test_a_literal_old_style_name_is_rejected(self) -> None:
        """The guard's own self-check: the pre-brand spelling must fail."""
        example = Module.from_source(
            "import os\n"
            "\n"
            "def read_settings():\n"
            '    return os.environ.get("USER_SESSION_COOKIE", "")\n'
        )
        assert example.is_env_reader
        names = example.environment_names()
        assert names, "the example reads the environment"
        assert not EnvironmentName(names[0][0]).is_allowed()

    def test_the_brand_composition_is_accepted(self) -> None:
        """A name composed from the brand value is what rule 5 asks for."""
        example = Module.from_source(
            "import os\n"
            "\n"
            "def read_settings(brand):\n"
            '    return os.environ.get(f"{brand}_USER_SESSION_COOKIE", "")\n'
        )
        names = example.environment_names()
        assert names and EnvironmentName(names[0][0]).is_allowed()
