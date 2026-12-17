"""Shortens a source file to its interface."""
from __future__ import annotations

import ast
import re
from collections.abc import Set

_DEFINITION = re.compile(
    r"^\s*(?:export\s+|public\s+|private\s+|pub\s+|static\s+|async\s+|default\s+)*"
    r"(?:class|def|function|func|fn|interface|type|struct|enum|trait|impl|const)\s+\w+")

type _Definition = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef


def outline(rel: str, text: str, keep: Set[str] = frozenset()) -> str:
    """Signatures and docstrings. Functions and classes named in `keep` stay complete."""
    if rel.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return _outline_by_line(text)
        return "\n".join(_python(tree.body, text.splitlines(), keep))
    return _outline_by_line(text)


def definitions(rel: str, text: str) -> frozenset[str]:
    """Public names of a Python module, methods as `Class.method`. Empty for other files."""
    if not rel.endswith(".py"):
        return frozenset()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return frozenset()
    names = set()
    for node in tree.body:
        if isinstance(node, _DEFINITIONS) and not node.name.startswith("_"):
            names.add(node.name)
            if isinstance(node, ast.ClassDef):
                names |= {f"{node.name}.{item.name}" for item in node.body
                          if isinstance(item, _DEFINITIONS) and not item.name.startswith("_")}
    return frozenset(names)


def changed_definitions(old: str, new: str) -> frozenset[str]:
    """Names of functions, methods and classes' members in `old` whose code is gone or different."""
    after = _bodies(new)
    return frozenset(name for name, body in _bodies(old).items() if after.get(name) != body)


def _bodies(text: str) -> dict[str, str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    return {node.name: ast.dump(node) for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)}


_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _python(body: list[ast.stmt], lines: list[str], keep: Set[str]) -> list[str]:
    shown: list[str] = []
    for node in body:
        if not isinstance(node, _DEFINITIONS) or node.name in keep:
            if isinstance(node, (*_DEFINITIONS, ast.Import, ast.ImportFrom, ast.Assign,
                                 ast.AnnAssign)):
                shown += lines[_first_line(node) - 1:node.end_lineno]
            continue
        head = lines[_first_line(node) - 1:node.body[0].lineno - 1] or [lines[node.lineno - 1]]
        shown += head
        if isinstance(node, ast.ClassDef):
            shown += _python(node.body, lines, keep)
        else:
            shown.append(" " * (node.col_offset + 4) + "...")
    return shown


def _first_line(node: ast.stmt) -> int:
    decorators = getattr(node, "decorator_list", [])
    return min([node.lineno, *(decorator.lineno for decorator in decorators)])


def _outline_by_line(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if _DEFINITION.match(line))
