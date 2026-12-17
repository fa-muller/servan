"""Works on one task until the project's check passes or the attempts run out.

Code decides what is done. The agent never reports success; it only changes files.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..abstractions import ProcessRunner
from ..agents import AgentError, CodingAgent, Usage
from ..config.project_config import RunConfig
from ..errors import ConfigError, MissingToolError, ProcessError
from ..files import is_test_path
from ..logging_setup import get_logger
from ..team.resolver import Team
from .prompts import engineer_prompt, tester_prompt
from .task import Task
from .workspace import Workspace

_log = get_logger("run.loop")

TESTER_TRIES = 2


@dataclass(frozen=True, slots=True)
class TaskResult:
    task: Task
    passed: bool
    attempts: int
    usage: Usage
    proven: bool
    failure: str = ""

    @property
    def summary(self) -> str:
        if not self.passed:
            return f"not done after {self.attempts} attempt(s)"
        proof = "tests failed before, pass now" if self.proven else "no test failed before the work"
        return f"done in {self.attempts} attempt(s); {proof}"


class TaskLoop:
    def __init__(self, agent: CodingAgent, runner: ProcessRunner, team: Team,
                 settings: RunConfig) -> None:
        if not settings.check:
            raise ConfigError('set [run] check = "..." in .servan.toml: the command that has to '
                              "pass for a task to count as done")
        self._agent = agent
        self._runner = runner
        self._team = team
        self._settings = settings
        self._check = settings.check

    def prepare(self, workspace: Workspace) -> None:
        if self._settings.setup:
            self._runner.run("sh", "-c", self._settings.setup, cwd=workspace.path)

    def run(self, workspace: Workspace, task: Task) -> TaskResult:
        start = workspace.head()
        usage = Usage()
        failure = self._judge(workspace)
        if failure is None:
            usage += self._write_tests(workspace, task)
            failure = self._judge(workspace)
        proven = failure is not None
        protected = workspace.test_files()

        failure = None
        for attempt in range(1, self._settings.attempts + 1):
            trouble = "The check passes, but no file was changed."
            try:
                usage += self._ask("engineer", engineer_prompt(task, self._check, failure),
                                   workspace)
            except AgentError as exc:
                # An agent can crash or hang after doing the work, so the check still decides.
                trouble = str(exc)
                _log.warning("%s attempt %d: %s", task.id, attempt, exc)
            workspace.restore([rel for rel in workspace.changed_files() if rel in protected])
            failure = self._judge(workspace)
            if not workspace.changed_files():
                failure = trouble if failure is None else f"{trouble}\n\n{failure}"
            _log.info("%s attempt %d: %s", task.id, attempt, "failed" if failure else "passed")
            if failure is None:
                workspace.commit(f"[{task.id}] {task.title}")
                return TaskResult(task, True, attempt, usage, proven)
        workspace.reset(start)
        return TaskResult(task, False, self._settings.attempts, usage, proven, failure or "")

    def _write_tests(self, workspace: Workspace, task: Task) -> Usage:
        """Commit tests that fail now. Without any, the task goes ahead unproven."""
        usage = Usage()
        problem = None
        before = workspace.head()
        for _ in range(TESTER_TRIES):
            workspace.reset(before)
            try:
                usage += self._ask("tester", tester_prompt(task, self._check, problem), workspace)
            except AgentError as exc:
                problem = str(exc)
                continue
            changed = workspace.changed_files()
            workspace.restore([rel for rel in changed if not is_test_path(rel)])
            if not workspace.changed_files():
                problem = "it added no test files."
            elif self._judge(workspace) is None:
                problem = "the new tests already pass, so they do not test the task."
            else:
                workspace.commit(f"[{task.id}] Tests: {task.title}")
                return usage
        _log.warning("%s: no failing test, %s", task.id, problem)
        workspace.reset(before)
        return usage

    def _ask(self, role: str, prompt: str, workspace: Workspace) -> Usage:
        model = self._team.get(role) or self._team["orchestrator"]
        return self._agent.work(prompt, workspace.path, model, role,
                                self._settings.timeout_minutes * 60).usage

    def _judge(self, workspace: Workspace) -> str | None:
        """None when the check passes, otherwise what it printed."""
        try:
            self._runner.run("sh", "-c", self._check, cwd=workspace.path,
                             timeout=self._settings.timeout_minutes * 60)
        except MissingToolError:
            raise
        except ProcessError as exc:
            return exc.output or str(exc)
        return None
