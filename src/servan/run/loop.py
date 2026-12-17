"""Takes one task from failing tests to a commit.

Code decides what is done. The engine only changes files; servan removes what the role may not
write, runs the check, keeps the best state and reports the current failure to the next attempt.
"""
from __future__ import annotations

from dataclasses import replace

from ..abstractions import ProcessRunner
from ..config.project_config import RunConfig
from ..engines import Assignment, Engine
from ..errors import ConfigError
from ..governance import AuditLog, EntitlementPolicy, Role
from ..llm import Usage
from ..logging_setup import get_logger
from ..tasks import Task, Verdict
from .implementation import Implementation
from .judge import Judge
from .record import TaskRecorder
from .result import TaskResult
from .workspace import Workspace

_log = get_logger("run.loop")

TESTER_TRIES = 3


class TaskLoop:
    def __init__(self, engine: Engine, runner: ProcessRunner, settings: RunConfig,
                 policy: EntitlementPolicy, audit: AuditLog, recorder: TaskRecorder) -> None:
        if not settings.check:
            raise ConfigError('set [run] check = "..." in .servan.toml: the command that has to '
                              "pass for a task to count as done")
        self._engine = engine
        self._runner = runner
        self._settings = settings
        self._check = settings.check
        self._attempts = settings.attempts or engine.default_attempts
        self._policy = policy
        self._audit = audit
        self._recorder = recorder

    def prepare(self, workspace: Workspace) -> None:
        if self._settings.setup:
            self._runner.run("sh", "-c", self._settings.setup, cwd=workspace.path)

    def run(self, workspace: Workspace, task: Task) -> TaskResult:
        judge = Judge(workspace, self._runner, self._check, self._settings.timeout_minutes * 60,
                      self._audit)
        start, given_tests, usage = workspace.head(), frozenset(workspace.test_files()), Usage()
        before = judge.verdict()
        if before.passed:
            usage = self._write_tests(workspace, judge, task, before)
            before = judge.verdict()
        own_tests = frozenset(workspace.test_files()) - given_tests
        result = Implementation(task, self._check, workspace, self._engine, judge, self._policy,
                                self._recorder, before, own_tests).run(self._attempts)
        if not result.passed:
            workspace.reset(start)
        return replace(result, usage=usage + result.usage)

    def _write_tests(self, workspace: Workspace, judge: Judge, task: Task,
                     before: Verdict) -> Usage:
        """Commit tests that fail now. Without any, the task goes ahead unproven."""
        usage, note = Usage(), ""
        start = workspace.head()
        for _ in range(TESTER_TRIES):
            workspace.reset(start)
            assignment = Assignment(Role.TESTER, task, self._check, before,
                                    lambda rel: self._policy.allows(Role.TESTER, rel), note)
            report = self._engine.work(assignment, workspace.path)
            usage += report.usage
            judge.enforce(assignment)
            if not workspace.changed_files():
                note = report.problem or "It added no test files."
            elif judge.verdict().passed:
                note = "The new tests already pass, so they do not test the task."
            else:
                workspace.commit(f"[{task.id}] Tests: {task.title}")
                return usage
        _log.warning("%s: no failing test. %s", task.id, note)
        workspace.reset(start)
        return usage
