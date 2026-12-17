"""File helpers: one encoding and one newline style on every platform."""
from __future__ import annotations

import os
from pathlib import Path

from .abstractions import ProcessRunner
from .errors import ProcessError

SKIP_DIRS = frozenset({".git", ".venv", "node_modules", "__pycache__",
                       ".pytest_cache", ".ruff_cache", "dist", "build"})


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def read_source(path: Path) -> str | None:
    """File content, or None when it is binary or unreadable."""
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def project_files(root: Path, runner: ProcessRunner) -> list[str]:
    """Sorted posix paths of the files git would track, or of a plain walk outside git."""
    try:
        listing = runner.run("git", "ls-files", "-z", "-co", "--exclude-standard", cwd=root)
    except ProcessError:
        return sorted(_walk(root))
    # The index still lists files deleted from the working tree, and merge conflicts twice.
    return sorted({rel for rel in listing.split("\0") if rel and (root / rel).is_file()})


def _walk(root: Path) -> list[str]:
    found: list[str] = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
        found += [(Path(folder) / name).relative_to(root).as_posix() for name in names]
    return found
