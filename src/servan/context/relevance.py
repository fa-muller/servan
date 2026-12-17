"""Orders a project's files by how much they matter for a task. No model involved."""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath

_PY_IMPORT = re.compile(r"(?m)^\s*(?:from\s+(\.*[\w.]*)\s+import\s+([\w, ]+)|import\s+([\w.]+))")
_JS_IMPORT = re.compile(r"""(?:from\s+|require\(\s*|import\s+)["'](\.[^"']+)["']""")
_JS_SUFFIXES = ("", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.js")

NAMED_IN_TASK, TOUCHED, NAMED_IN_FAILURE, IMPORTED, SAME_STEM, IMPORTED_INDIRECTLY = (
    100, 80, 60, 50, 20, 10)


def rank(files: Mapping[str, str], task: str, failure: str,
         touched: Iterable[str] = ()) -> list[str]:
    """Most relevant first. Files without any sign of relevance are last, in name order."""
    scores = dict.fromkeys(files, 0)
    for rel in files:
        name = PurePosixPath(rel).name
        if rel in task or (name in task and not name.startswith("__")):
            scores[rel] += NAMED_IN_TASK
        if rel in failure:
            scores[rel] += NAMED_IN_FAILURE
    for rel in touched:
        if rel in scores:
            scores[rel] += TOUCHED
    relevant = [rel for rel, score in scores.items() if score]
    for rel in relevant:
        for target in imports(rel, files):
            scores[target] += IMPORTED
            for further in imports(target, files):
                scores[further] += IMPORTED_INDIRECTLY
        stem = PurePosixPath(rel).stem.removeprefix("test_").removesuffix("_test")
        for other in files:
            if other != rel and PurePosixPath(other).stem == stem:
                scores[other] += SAME_STEM
    return sorted(files, key=lambda rel: (-scores[rel], rel))


def imports(rel: str, files: Mapping[str, str]) -> set[str]:
    """Files of the project that this file imports."""
    folder = posixpath.dirname(rel)
    found: set[str] = set()
    if rel.endswith(".py"):
        for module, names, plain in _PY_IMPORT.findall(files[rel]):
            for path in _python_paths(module or plain, names, folder):
                found |= {path} & files.keys()
    else:
        for target in _JS_IMPORT.findall(files[rel]):
            base = posixpath.normpath(posixpath.join(folder, target))
            found |= {base + suffix for suffix in _JS_SUFFIXES} & files.keys()
    return found - {rel}


def _python_paths(module: str, names: str, folder: str) -> Iterable[str]:
    level = len(module) - len(module.lstrip("."))
    path = module.lstrip(".").replace(".", "/")
    if level:
        for _ in range(level - 1):
            folder = posixpath.dirname(folder)
        roots = [folder]
    else:
        roots = ["", "src", folder]
    parts = [path, *(f"{path}/{name.strip()}".lstrip("/") for name in names.split(",") if name)]
    for root in roots:
        for part in parts:
            base = posixpath.join(root, part) if part else root
            yield f"{base}.py"
            yield f"{base}/__init__.py"
