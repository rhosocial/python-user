# src/rhosocial/user/rbac/condition.py
"""ABAC condition parser and evaluator (no eval, fail-closed).

Supported syntax::

    attr == value          # equality
    attr != value          # inequality
    attr >  value           # greater-than (numeric/datetime)
    attr >= value          # greater-or-equal
    attr <  value           # less-than
    attr <= value          # less-or-equal
    attr in [a, b, c]      # membership
    attr not_in [a, b]     # non-membership
    attr exists            # attribute is present (non-None)
    cond and cond          # logical AND
    cond or cond           # logical OR
    (cond)                 # grouping

Operands:
- ``user.<field>`` — resolved from the user object
- bare token — resolved from ``resource_attrs`` dict, or literal

The parser is a small recursive-descent implementation; ``eval`` is never
used. Unknown operators or parse errors make the condition evaluate to
``False`` (fail-closed).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Optional


# -----------------------------------------------------------------------
# Tokenizer
# -----------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"""
    \s*(
        \]\s*                        # close-bracket
        | \[\s*                      # open-bracket
        | \(                         # open-paren
        | \)                         # close-paren
        | ,                          # comma
        | !=                         # neq
        | ==                         # eq
        | >=                         # gte
        | <=                         # lte
        | >                          # gt
        | <                          # lt
        | and                        # logical-and
        | or                         # logical-or
        | not_in                     # not-in
        | in                         # in
        | exists                      # exists
        | [A-Za-z_][A-Za-z0-9_.]*    # identifier (dots allowed: user.email)
        | [^\s\]\[(),]+              # bare literal (numbers, strings)
    )
    """,
    re.VERBOSE,
)


@dataclass
class Token:
    kind: str
    value: str


def _tokenize(text: str) -> List[Token]:
    tokens: List[Token] = []
    pos = 0
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m or not m.group(1):
            remaining = text[pos:].strip()
            if not remaining:
                break
            # Skip unknown whitespace
            if text[pos].isspace():
                pos += 1
                continue
            # Unknown char — fail-closed
            return []
        raw = m.group(1).strip()
        if not raw:
            pos = m.end()
            continue
        tokens.append(Token(kind="tok", value=raw))
        pos = m.end()
    return tokens


# -----------------------------------------------------------------------
# AST
# -----------------------------------------------------------------------

@dataclass
class Comparison:
    left: str
    op: str
    right: str


@dataclass
class InList:
    left: str
    op: str  # "in" or "not_in"
    items: List[str]


@dataclass
class Exists:
    attr: str


@dataclass
class And:
    left: Any
    right: Any


@dataclass
class Or:
    left: Any
    right: Any


# -----------------------------------------------------------------------
# Parser (recursive descent)
# -----------------------------------------------------------------------

class _Parser:
    def __init__(self, tokens: List[Token]):
        self._tokens = tokens
        self._pos = 0

    def _peek(self) -> Optional[Token]:
        if self._pos < len(self._tokens):
            return self._tokens[self._pos]
        return None

    def _next(self) -> Optional[Token]:
        t = self._peek()
        if t is not None:
            self._pos += 1
        return t

    def _match(self, value: str) -> bool:
        t = self._peek()
        if t is not None and t.value.lower() == value:
            self._pos += 1
            return True
        return False

    def parse(self):
        if not self._tokens:
            return None
        return self._or_expr()

    def _or_expr(self):
        left = self._and_expr()
        if left is None:
            return None
        while self._match("or"):
            right = self._and_expr()
            if right is None:
                return None
            left = Or(left, right)
        return left

    def _and_expr(self):
        left = self._primary()
        if left is None:
            return None
        while self._match("and"):
            right = self._primary()
            if right is None:
                return None
            left = And(left, right)
        return left

    def _primary(self):
        if self._match("("):
            expr = self._or_expr()
            if not self._match(")"):
                return None
            return expr
        return self._comparison()

    def _comparison(self):
        t = self._next()
        if t is None:
            return None
        left = t.value
        # exists
        if self._match("exists"):
            return Exists(left)
        # in / not_in
        if self._match("not_in") or self._match("in"):
            op = "not_in" if t is None else None
            # Determine which matched
            if self._pos > 0 and self._tokens[self._pos - 1].value.lower() == "not_in":
                op = "not_in"
            else:
                op = "in"
            if not self._match("["):
                return None
            items: List[str] = []
            while True:
                it = self._next()
                if it is None:
                    return None
                items.append(it.value)
                if self._match("]"):
                    break
                if not self._match(","):
                    return None
            return InList(left, op, items)
        # comparison operators
        opt = self._next()
        if opt is None:
            return None
        op_val = opt.value
        if op_val not in ("==", "!=", ">", ">=", "<", "<="):
            return None
        rt = self._next()
        if rt is None:
            return None
        return Comparison(left, op_val, rt.value)


def _parse(condition: str):
    tokens = _tokenize(condition)
    return _Parser(tokens).parse()


# -----------------------------------------------------------------------
# Evaluator
# -----------------------------------------------------------------------

def _resolve_token(token: str, resource_attrs, user, *, strict: bool = False):
    """Resolve a token to its value.

    Args:
        strict: if True, return ``None`` for tokens not found in
                ``resource_attrs`` or on ``user`` (used by ``exists``).
    """
    if token.startswith("user.") and user is not None:
        return getattr(user, token[5:], None)
    if resource_attrs is not None and token in resource_attrs:
        return resource_attrs[token]
    if strict:
        return None
    # Try numeric coercion for bare literals
    try:
        return int(token)
    except ValueError:
        pass
    try:
        return float(token)
    except ValueError:
        pass
    return token


def _coerce_pair(lval, rval):
    if isinstance(lval, bool) or isinstance(rval, bool):
        return lval, rval
    if isinstance(lval, (int, float)) and isinstance(rval, str):
        try:
            return lval, type(lval)(rval)
        except ValueError:
            return lval, rval
    if isinstance(rval, (int, float)) and isinstance(lval, str):
        try:
            return type(rval)(lval), rval
        except ValueError:
            return lval, rval
    return lval, rval


def _eval_node(node, resource_attrs, user) -> bool:
    if node is None:
        return False
    if isinstance(node, Exists):
        return _resolve_token(node.attr, resource_attrs, user, strict=True) is not None
    if isinstance(node, InList):
        val = _resolve_token(node.left, resource_attrs, user)
        items = [_resolve_token(i, resource_attrs, user) for i in node.items]
        result = val in items
        return (not result) if node.op == "not_in" else result
    if isinstance(node, Comparison):
        lval = _resolve_token(node.left, resource_attrs, user)
        rval = _resolve_token(node.right, resource_attrs, user)
        lval, rval = _coerce_pair(lval, rval)
        try:
            if node.op == "==":
                return lval == rval
            if node.op == "!=":
                return lval != rval
            if node.op == ">":
                return lval > rval
            if node.op == ">=":
                return lval >= rval
            if node.op == "<":
                return lval < rval
            if node.op == "<=":
                return lval <= rval
        except TypeError:
            return False
        return False
    if isinstance(node, And):
        return _eval_node(node.left, resource_attrs, user) and \
               _eval_node(node.right, resource_attrs, user)
    if isinstance(node, Or):
        return _eval_node(node.left, resource_attrs, user) or \
               _eval_node(node.right, resource_attrs, user)
    return False


def eval_condition(condition: str, resource_attrs: Optional[dict], user) -> bool:
    """Parse and evaluate an ABAC condition string (fail-closed)."""
    try:
        ast = _parse(condition)
        return _eval_node(ast, resource_attrs, user)
    except Exception:
        return False
