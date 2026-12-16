# tests/rbac/test_deletion_paths.py
"""Roles, groups and users are deleted through their workflows, not by row.

The data layer catches the dangerous consequences (joins cascade, a parent
group is restricted), but a bare ``role.delete()`` still skips the semantic
guards and the epoch bump. This guard keeps this repository's own code on the
sanctioned path; external scripts are covered by the constraints and by
``rar-user integrity``.
"""

from __future__ import annotations

import ast
import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parents[2] / "src"

#: Classes whose rows must not be removed by a bare model call.
PROTECTED = ("User", "AsyncUser", "Role", "AsyncRole", "Group", "AsyncGroup")

#: The files that own the sanctioned procedures (and the models themselves).
ALLOWED = {
    "rhosocial/user_app/management.py",
    "rhosocial/user/identity/deletion.py",
    "rhosocial/user/rbac/models.py",
    "rhosocial/user/rbac/groups.py",
}

_BOUNDARY = re.compile(r"\b(" + "|".join(PROTECTED) + r")\b")


def _python_files():
    for path in SRC.rglob("*.py"):
        relative = path.relative_to(SRC).as_posix()
        if relative in ALLOWED:
            continue
        if "__pycache__" in relative:
            continue
        yield path, relative


def _offending_calls(tree: ast.AST):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr not in ("delete", "delete_all"):
            continue
        receiver = ast.unparse(func.value)
        match = _BOUNDARY.search(receiver)
        if match is not None:
            yield node.lineno, func.attr, receiver


def test_no_module_deletes_a_protected_row_by_bare_model_call() -> None:
    offences = []
    for path, relative in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for line, method, receiver in _offending_calls(tree):
            offences.append(f"{relative}:{line}: {receiver}.{method}()")

    assert offences == [], (
        "delete roles/groups/users through user_app.management or "
        "identity.deletion instead:\n" + "\n".join(offences)
    )


def test_the_guard_recognises_a_bare_delete() -> None:
    tree = ast.parse(
        "Role.query().where(Role.c.name == 'x').delete_all()\n"
        "for row in Group.query().all():\n"
        "    row.delete_allowed = True\n"
    )

    found = list(_offending_calls(tree))

    assert found and found[0][1] == "delete_all"
    assert len(found) == 1
