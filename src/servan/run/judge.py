"""Runs the project's check and enforces entitlements in the worktree."""
from __future__ import annotations

from ..abstractions import ProcessRunner
from ..engines import Assignment
from ..errors import MissingToolError, ProcessError
from ..governance import AuditLog
from ..tasks import Verdict, read_failure
from .workspace import Workspace


class Judge:
    def __init__(self, workspace: Workspace, runner: ProcessRunner, check: str, timeout: float,
                 audit: AuditLog) -> None:
        self._workspace = workspace
        self._runner = runner
        self._check = check
        self._timeout = timeout
        self._audit = audit

    def verdict(self) -> Verdict:
        try:
            self._runner.run("sh", "-c", self._check, cwd=self._workspace.path,
                             timeout=self._timeout)
        except MissingToolError:
            raise
        except ProcessError as exc:
            return read_failure(exc.output or str(exc))
        return Verdict(passed=True)

    def enforce(self, assignment: Assignment) -> list[str]:
        """Undo what the role may not write, whichever way the engine wrote it."""
        refused = [rel for rel in self._workspace.changed_files() if not assignment.may_write(rel)]
        self._workspace.restore(refused)
        self._audit.refuse(assignment.task.id, assignment.role, refused)
        return refused
