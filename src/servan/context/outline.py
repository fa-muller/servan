"""Shortens a source file to its interface."""
from __future__ import annotations

import ast
import re
from collections.abc import Iterator, Set

_DEFINITION = re.compile(
    r"^\s*(?:export\s+|public\s+|private\s+|pub\s+|static\s+|async\s+|default\s+)*"
    r"(?:class|def|function|func|fn|interface|type|struct|enum|trait|impl|const)\s+\w+")
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFINITIONS = (*_FUNCTIONS, ast.ClassDef)


def outline(rel: str, text: str, keep: Set[str] = frozenset()) -> str:
    """Imports, assignments and signatures, without docstrings and bodies.

    Functions and classes named in `keep` stay complete.
    """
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
    """Functions of `old` whose code is gone or different, methods as `Class.method`."""
    after = _bodies(new)
    return frozenset(name for name, body in _bodies(old).items() if after.get(name) != body)


def _bodies(text: str) -> dict[str, str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    return dict(_functions(tree))


def _functions(node: ast.AST, prefix: str = "") -> Iterator[tuple[str, str]]:
    """Named with their classes, because two classes can have a method of the same name."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _FUNCTIONS):
            yield prefix + child.name, ast.dump(child)
        elif isinstance(child, ast.ClassDef):
            yield from _functions(child, f"{prefix}{child.name}.")
        else:
            yield from _functions(child, prefix)


def _python(body: list[ast.stmt], lines: list[str], keep: Set[str]) -> list[str]:
    shown: list[str] = []
    for node in body:
        if not isinstance(node, _DEFINITIONS):
            if isinstance(node, ast.Import | ast.ImportFrom | ast.Assign | ast.AnnAssign):
                shown += lines[node.lineno - 1:node.end_lineno]
            continue
        start, first = _first_line(node) - 1, node.body[0]
        # A body that starts on the line of the signature leaves nothing to cut.
        if node.name in keep or lines[first.lineno - 1][:first.col_offset].strip():
            shown += lines[start:node.end_lineno]
            continue
        shown += lines[start:_first_line(first) - 1]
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
