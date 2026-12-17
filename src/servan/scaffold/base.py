"""Where scaffold content comes from, and how scaffolding fails."""
from __future__ import annotations

import abc
from pathlib import Path

from ..errors import ServanError

EXECUTABLE_DIRS = (".githooks", "tools")
HOOKS_DIR = ".githooks"


class ScaffoldError(ServanError):
    """The target is unusable or a setup step failed."""
    exit_code = 2


class TemplateSource(abc.ABC):
    @abc.abstractmethod
    def read_files(self) -> dict[str, bytes]:
        """Every template file, keyed by its posix path relative to the project root."""


def write_template_file(path: Path, rel: str, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if rel.partition("/")[0] in EXECUTABLE_DIRS:
        path.chmod(path.stat().st_mode | 0o111)
