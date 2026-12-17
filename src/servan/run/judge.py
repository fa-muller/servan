"""Runs the project's check and enforces entitlements in the worktree."""
from __future__ import annotations

from ..abstractions import ProcessRunner
from ..engines import Assignment
from ..errors import MissingToolError, ProcessError
from ..governance import AuditLog, Redactor
from ..tasks import Verdict, read_failure
from .workspace import Workspace

# Python decides by size and second whether a file has changed. servan edits faster than that, and a
# check would then run the previous version.
NO_BYTECODE = "export PYTHONDONTWRITEBYTECODE=1"
NOT_ENTITLED = "the role may not write there"
CONFIDENTIAL = ("they contain values from confidential files that "
                "identify people; write code that works without naming them")


class Judge:
    def __init__(self, workspace: Workspace, runner: ProcessRunner, checks: list[str],
                 timeout: float, audit: AuditLog, redactor: Redactor) -> None:
        self._workspace = workspace
        self._runner = runner
        self._checks = checks
        self._timeout = timeout
        self._audit = audit
        self._redactor = redactor
        self.refused: list[str] = []

    def verdict(self) -> Verdict:
        """All checks have to pass. The first one that fails is reported."""
        try:
            for check in self._checks:
                self._runner.run("sh", "-c", f"{NO_BYTECODE}; {check}", cwd=self._workspace.path,
                                 timeout=self._timeout)
        except MissingToolError:
            raise
        except ProcessError as exc:
            return read_failure(exc.output or str(exc))
        return Verdict(passed=True)

    def note_refusals(self, assignment: Assignment, paths: tuple[str, ...]) -> None:
        """Log writes that an engine has already refused."""
        self._log(assignment, list(paths), NOT_ENTITLED)

    def _log(self, assignment: Assignment, paths: list[str], reason: str) -> None:
        self._audit.refuse(assignment.task.id, assignment.role, paths, reason)
        self.refused += [f"`{rel}`: {reason}" for rel in paths]

    def enforce(self, assignment: Assignment) -> str:
        """Undo what the role may not write, whichever way the engine wrote it.

        Returns what to tell the next attempt. Values from confidential files are refused in any
        file, or the next role would read them there.
        """
        changed = self._workspace.changed_files()
        forbidden = [rel for rel in changed if not assignment.may_write(rel)]
        leaking = [rel for rel in changed if rel not in forbidden
                   and self._redactor.identifies(self._workspace.read(rel) or "")]
        self._workspace.restore(forbidden + leaking)
        for paths, reason in ((forbidden, NOT_ENTITLED), (leaking, CONFIDENTIAL)):
            self._log(assignment, paths, reason)
        return " ".join(f"Your changes to {', '.join(paths)} were undone: {reason}."
                        for paths, reason in ((forbidden, NOT_ENTITLED), (leaking, CONFIDENTIAL))
                        if paths)
