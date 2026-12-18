"""Where scaffold content comes from, and how scaffolding fails."""
from __future__ import annotations

import abc
from collections.abc import Sequence
from pathlib import Path

from ..abstractions import ProcessRunner
from ..errors import MissingToolError, ProcessError, ServanError
from ..files import write_text

HOOKS_DIR = ".githooks"
EXECUTABLE_DIRS = (HOOKS_DIR, "tools")
BD_MISSING = "`bd` not found; install Beads (github.com/gastownhall/beads) or pass --no-bd"


class ScaffoldError(ServanError):
    """The target is unusable or a setup step failed."""
    exit_code = 2


class TemplateSource(abc.ABC):
    @abc.abstractmethod
    def read_files(self) -> dict[str, bytes]:
        """Every template file, keyed by its posix path relative to the project root."""


def is_executable(rel: str) -> bool:
    return rel.partition("/")[0] in EXECUTABLE_DIRS


def write_template_file(path: Path, rel: str, content: bytes) -> None:
    try:
        text = None if b"\0" in content else content.decode()
    except UnicodeDecodeError:
        text = None
    if text is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    else:
        # The template may come from a checkout of servan on Windows, with CRLF in it.
        write_text(path, text.replace("\r\n", "\n"))
    if is_executable(rel):
        path.chmod(path.stat().st_mode | 0o111)


def mark_executable(runner: ProcessRunner, root: Path, rels: Sequence[str]) -> None:
    """In the index as well, because git on Windows cannot take the mode from the file."""
    if rels:
        runner.run("git", "update-index", "--add", "--chmod=+x", "--", *rels, cwd=root)


def init_ledger(runner: ProcessRunner, root: Path) -> None:
    try:
        # Without the flag bd appends its own section to AGENTS.md.
        runner.run("bd", "init", "--skip-agents", cwd=root)
    except MissingToolError as exc:
        raise ScaffoldError(BD_MISSING) from exc
    except ProcessError as exc:
        raise ScaffoldError(f"{brief(exc)}; repair the ledger in {root} or pass --no-bd") from exc


def brief(error: ProcessError) -> str:
    """The first line. Git and bd like to add a page of advice."""
    return str(error).strip().partition("\n")[0]
