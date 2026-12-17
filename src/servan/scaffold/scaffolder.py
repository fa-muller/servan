"""Creates a new project from the template."""
from __future__ import annotations

import pathlib

from ..abstractions import ProcessRunner
from ..errors import ProcessError
from .base import HOOKS_DIR, ScaffoldError, TemplateSource, write_template_file


class ScaffoldService:
    def __init__(self, templates: TemplateSource, runner: ProcessRunner) -> None:
        self._templates = templates
        self._runner = runner

    def create(self, target: pathlib.Path, with_ledger: bool = True) -> pathlib.Path:
        target = target.expanduser().resolve()
        if target.exists() and any(target.iterdir()):
            raise ScaffoldError(f"target directory is not empty: {target}")
        for rel, content in self._templates.read_files().items():
            write_template_file(target / rel, rel, content)
        self._runner.run("git", "init", cwd=target)
        if with_ledger:
            try:
                self._runner.run("bd", "init", "--skip-agents", cwd=target)
            except ProcessError as exc:
                raise ScaffoldError(f"`bd init` failed ({exc}); install Beads or rerun in an "
                                    "empty directory with --no-bd") from exc
        # After `bd init`, which points core.hooksPath at its own hooks.
        self._runner.run("git", "config", "core.hooksPath", HOOKS_DIR, cwd=target)
        self._runner.run("git", "add", "-A", cwd=target)
        self._runner.run("git", "commit", "-m", "[init] servan scaffold", cwd=target)
        return target
