"""Takes one task from failing tests to a commit.

Code decides what is done. The engine only changes files; servan removes what the role may not
write, runs the check, keeps the best state and reports the current failure to the next attempt.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..abstractions import ProcessRunner
from ..config.project_config import RunConfig
from ..engines import Assignment, Engine
from ..errors import ConfigError
from ..governance import AccessPolicy, AuditLog, Role
from ..llm import Usage
from ..logging_setup import get_logger
from ..tasks import Task, Verdict
from .confidential import ConfidentialData
from .implementation import Implementation
from .judge import Judge
from .record import TaskRecorder
from .result import TaskResult
from .workspace import Workspace

_log = get_logger("run.loop")

TESTER_TRIES = 3
SHOWN = 8


class TaskLoop:
    def __init__(self, engine: Engine, runner: ProcessRunner, settings: RunConfig,
                 policy: AccessPolicy, data: ConfidentialData, audit: AuditLog,
                 recorder: TaskRecorder) -> None:
        if not settings.check:
            raise ConfigError('set [run] check = "..." in .servan.toml: the command that has to '
                              "pass for a task to count as done")
        exposed = data.exposed()
        if exposed:
            more = f" and {len(exposed) - SHOWN} more" if len(exposed) > SHOWN else ""
            raise ConfigError(
                f"{', '.join(exposed[:SHOWN])}{more} name people from the confidential files, and "
                "roles without clearance read these files; remove the values or list the files "
                "under [data] confidential in .servan.toml")
        self._engine = engine
        self._runner = runner
        self._settings = settings
        self._check = settings.check
        self._attempts = settings.attempts or engine.default_attempts
        self._policy = policy
        self._data = data
        self._audit = audit
        self._recorder = recorder

    def prepare(self, workspace: Workspace) -> None:
        if self._settings.setup:
            self._runner.run("sh", "-c", self._settings.setup, cwd=workspace.path)

    def open(self, root: Path) -> Workspace:
        return Workspace(root, self._runner, self._data.files)

    def run(self, workspace: Workspace, task: Task) -> TaskResult:
        self._policy.model(task.role)  # an unknown role should fail before any work
        start, given_tests, usage = workspace.head(), frozenset(workspace.test_files()), Usage()
        workspace.reveal(False)
        judge = self._judge(workspace, [self._check])
        before = judge.verdict()
        if task.check:
            # What worked before has to keep working, next to the task's own check.
            kept = [self._check] if before.passed else []
            judge = self._judge(workspace, [task.check, *kept])
            before = judge.verdict()
        if before.passed:
            usage = self._write_tests(workspace, judge, task, before)
        own_tests = frozenset(workspace.test_files()) - given_tests
        workspace.reveal(self._policy.cleared(task.role))
        work = Implementation(task, task.check or self._check, workspace, self._engine, judge,
                              self._policy, self._data, self._recorder, judge.verdict(),
                              own_tests, self._settings.review)
        result = work.run(self._attempts)
        if not result.passed:
            workspace.reset(start)
        # The result ends up in the ledger, which everybody reads.
        return replace(result, usage=usage + result.usage,
                       failure=self._data.redactor.redact(result.failure))

    def _judge(self, workspace: Workspace, checks: list[str]) -> Judge:
        return Judge(workspace, self._runner, checks, self._settings.timeout_minutes * 60,
                     self._audit, self._data.redactor)

    def _write_tests(self, workspace: Workspace, judge: Judge, task: Task,
                     before: Verdict) -> Usage:
        """Commit tests that fail now. Without any, the task goes ahead unproven."""
        usage, note = Usage(), ""
        start = workspace.head()
        for _ in range(TESTER_TRIES):
            workspace.reset(start)
            assignment = Assignment(Role.TESTER, task, task.check or self._check, before,
                                    lambda rel: self._policy.may_write(Role.TESTER, rel), note,
                                    access=self._data.access(Role.TESTER))
            report = self._engine.work(assignment, workspace.path)
            usage += report.usage
            judge.enforce(assignment)
            if not workspace.changed_files():
                note = report.problem or "It added no test files."
            elif judge.verdict().passed:
                note = "The new tests already pass, so they do not test the task."
            else:
                workspace.commit(f"[{task.id}] Tests: {self._data.for_the_record(task).title}")
                return usage
        _log.warning("%s: no failing test. %s", task.id, note)
        workspace.reset(start)
        return usage
