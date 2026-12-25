# tests/test_session_state_shape.py
"""No module keeps a session map.

The standalone session is stateless by shape: a signed cookie plus a per-request
read of the account row. A module-level dictionary (or set/list) whose name says
"session" would put the state back in the process, where a second worker or a
restart silently loses it. This guard looks at the syntax, not at the literal,
so a future map fails wherever it appears.
"""

from __future__ import annotations

import ast
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SRC = HERE / "src"
APPS = HERE / "apps" / "user_app" / "src"

#: Container constructors a in-process session store could be built with.
CONTAINER_CALLS = frozenset(
    {
        "dict", "list", "set", "defaultdict", "OrderedDict",
        "WeakValueDictionary", "WeakKeyDictionary", "Counter",
    }
)


class Module:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.tree = ast.parse(path.read_text(encoding="utf-8-sig"))

    @classmethod
    def from_source(cls, text: str, name: str = "session_example.py") -> "Module":
        module = cls.__new__(cls)
        module.path = Path(name)
        module.tree = ast.parse(text)
        return module

    def module_level_names(self) -> list[str]:
        """Names bound at module scope by an assignment or an annotation."""
        names: list[str] = []
        for node in self.tree.body:
            if isinstance(node, ast.Assign):
                names.extend(
                    target.id
                    for target in node.targets
                    if isinstance(target, ast.Name)
                )
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                names.append(node.target.id)
        return names

    def container_bindings(self) -> list[tuple[str, int]]:
        found: list[tuple[str, int]] = []
        for node in self.tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                value = node.value
                name = self.bound_name(node)
                if name is None:
                    continue
                if self.is_container(value):
                    found.append((name, node.lineno))
        return found

    @staticmethod
    def bound_name(node: ast.AST) -> str | None:
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        if isinstance(target, ast.Name):
            return target.id
        return None

    @staticmethod
    def is_container(value: ast.AST | None) -> bool:
        if isinstance(value, (ast.Dict, ast.List, ast.Set)):
            return True
        if isinstance(value, ast.Call):
            function = value.func
            if isinstance(function, ast.Name) and function.id in CONTAINER_CALLS:
                return True
            if isinstance(function, ast.Attribute) and function.attr in CONTAINER_CALLS:
                return True
        return False

    def session_containers(self) -> list[tuple[str, int]]:
        return [
            (name, line)
            for name, line in self.container_bindings()
            if "session" in name.lower()
        ]

    def session_globals(self) -> list[str]:
        found: list[str] = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Global):
                found.extend(name for name in node.names if "session" in name.lower())
        return found


class SourceScan:
    def __init__(self, *paths: Path) -> None:
        self._paths = paths

    def modules(self) -> list[Module]:
        return [
            Module(path)
            for root in self._paths
            for path in root.rglob("*.py")
            if "__pycache__" not in path.parts
        ]


class TestNoInProcessSessionState:
    def test_no_module_binds_a_session_container(self) -> None:
        offenders = [
            (module.path, name, line)
            for module in SourceScan(SRC, APPS).modules()
            for name, line in module.session_containers()
        ]

        assert offenders == [], f"module-level session container: {offenders}"

    def test_no_function_declares_a_session_name_global(self) -> None:
        offenders = [
            (module.path, module.session_globals())
            for module in SourceScan(SRC, APPS).modules()
            if module.session_globals()
        ]

        assert offenders == [], f"session name declared global: {offenders}"

    def test_the_scan_notices_a_session_map(self) -> None:
        """The guard's own self-check: a session dict must fail it."""
        example = Module.from_source(
            "_SESSIONS: dict[str, str] = {}\n"
            "SESSIONS = dict()\n"
            "COOKIE_NAME = 'RHOSOCIAL_SESSION'\n"
            "def remember():\n"
            "    global SESSIONS\n"
        )
        assert example.session_containers(), example.session_containers()
        assert example.session_globals() == ["SESSIONS"]
