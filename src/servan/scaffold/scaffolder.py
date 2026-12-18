"""Creates a new project from the template."""
from __future__ import annotations

import pathlib

from ..abstractions import ProcessRunner
from ..errors import MissingToolError, ProcessError
from .base import (
    BD_MISSING,
    HOOKS_DIR,
    ScaffoldError,
    TemplateSource,
    brief,
    init_ledger,
    is_executable,
    mark_executable,
    write_template_file,
)


class ScaffoldService:
    def __init__(self, templates: TemplateSource, runner: ProcessRunner) -> None:
        self._templates = templates
        self._runner = runner

    def create(self, target: pathlib.Path, with_ledger: bool = True) -> pathlib.Path:
        target = target.expanduser().resolve()
        if target.is_file():
            raise ScaffoldError(f"{target} is a file; name a folder that is empty or new")
        if target.exists() and any(target.iterdir()):
            raise ScaffoldError(f"target directory is not empty: {target}")
        self._check_tools(with_ledger)
        files = self._templates.read_files()
        for rel, content in files.items():
            write_template_file(target / rel, rel, content)
        try:
            self._runner.run("git", "init", cwd=target)
            if with_ledger:
                init_ledger(self._runner, target)
            # After `bd init`, which points core.hooksPath at its own hooks.
            self._runner.run("git", "config", "core.hooksPath", HOOKS_DIR, cwd=target)
            self._runner.run("git", "add", "-A", cwd=target)
            mark_executable(self._runner, target, sorted(filter(is_executable, files)))
            self._runner.run("git", "commit", "-m", "[init] servan scaffold", cwd=target)
        except ProcessError as exc:
            raise ScaffoldError(f"{brief(exc)}; the files are already in {target}, so fix the "
                                "cause and finish there with git") from exc
        return target

    def _check_tools(self, with_ledger: bool) -> None:
        """Before anything is written, or the second try would find the folder in use."""
        try:
            self._runner.run("git", "var", "GIT_COMMITTER_IDENT")
        except MissingToolError as exc:
            raise ScaffoldError("`git` not found; install git and run this again") from exc
        except ProcessError as exc:
            raise ScaffoldError("git does not know who commits; set user.name and user.email "
                                "with `git config --global` and run this again") from exc
        if not with_ledger:
            return
        try:
            self._runner.run("bd", "--version")
        except MissingToolError as exc:
            raise ScaffoldError(BD_MISSING) from exc
        except ProcessError as exc:
            raise ScaffoldError(f"{brief(exc)}; repair Beads or pass --no-bd") from exc
