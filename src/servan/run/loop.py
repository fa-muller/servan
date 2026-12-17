"""Works on one task until the project's check passes or the attempts run out.

Code decides what is done. The engine only changes files; servan removes what the role may not
write, runs the check, keeps the best state and reports the current failure to the next attempt.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from ..abstractions import ProcessRunner
from ..config.project_config import RunConfig
from ..engines import Assignment, Engine
from ..errors import ConfigError, MissingToolError, ProcessError
from ..governance import AuditLog, EntitlementPolicy, Role
from ..llm import Usage
from ..logging_setup import get_logger
from ..tasks import Task, Verdict, read_failure
from .record import TaskRecorder
from .workspace import Workspace

_log = get_logger("run.loop")

TESTER_TRIES = 3
PATIENCE = 4


@dataclass(frozen=True, slots=True)
class TaskResult:
    task: Task
    passed: bool
    attempts: int
    usage: Usage
    proof: tuple[str, ...] = ()
    failure: str = ""
    branch: str = ""

    @property
    def summary(self) -> str:
        if not self.passed:
            return (f"not done after {self.attempts} attempt(s)"
                    + (f", best state on branch {self.branch}" if self.branch else ""))
        proof = (f"{len(self.proof)} test(s) that failed before pass now" if self.proof
                 else "no test failed before the work")
        return f"done in {self.attempts} attempt(s); {proof}"


@dataclass(frozen=True, slots=True)
class _State:
    """The best version so far: a commit in the worktree and what the check says about it."""
    commit: str
    verdict: Verdict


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
        start = workspace.head()
        usage = Usage()
        before = self._judge(workspace)
        if before.passed:
            usage = self._write_tests(workspace, task, before)
            before = self._judge(workspace)
        result = self._implement(workspace, task, before)
        if not result.passed:
            workspace.reset(start)
        return replace(result, usage=usage + result.usage)

    def _implement(self, workspace: Workspace, task: Task, before: Verdict) -> TaskResult:
        base = _State(workspace.head(), before)
        best, usage, note, stuck = base, Usage(), "", 0
        all_refused: set[str] = set()
        tests = frozenset(workspace.test_files())
        proof = tuple(failure.test for failure in before.failures) or (
            () if before.passed else ("the check as a whole",))

        def may_write(rel: str) -> bool:
            return self._policy.allows(Role.ENGINEER, rel, tests)

        for attempt in range(1, self._attempts + 1):
            assignment = Assignment(Role.ENGINEER, task, self._check, best.verdict, may_write, note,
                                    tuple(workspace.changed_since(base.commit)), stuck)
            report = self._engine.work(assignment, workspace.path)
            usage += report.usage
            refused = self._enforce(workspace, assignment)
            all_refused |= set(refused)
            changed = bool(workspace.changed_files())
            verdict = self._judge(workspace) if changed else best.verdict
            _log.info("%s attempt %d: %s", task.id, attempt, _describe(verdict) if changed
                      else f"nothing to judge, {report.problem}")
            if verdict.passed and changed:
                usage += self._review(workspace, replace(assignment, verdict=verdict))
                self._recorder.record(workspace, task, base.commit, proof, attempt,
                                      self._engine.model_names, tuple(sorted(all_refused)))
                workspace.amend_since(base.commit, f"[{task.id}] {task.title}")
                return TaskResult(task, True, attempt, usage, proof)
            improved = best.verdict.worse_than(verdict)
            stuck = 0 if improved else stuck + 1
            if not changed:
                note = report.problem or _refusal(refused) or "No file was changed."
            elif verdict.worse_than(best.verdict):
                workspace.reset(best.commit)
                note = _undone(verdict, best.verdict)
            else:
                workspace.commit(f"[{task.id}] attempt {attempt}")
                best, note = _State(workspace.head(), verdict), _refusal(refused)
            if stuck >= PATIENCE and best.commit != base.commit:
                # The same few tests keep failing. A different approach needs a clean start.
                workspace.reset(base.commit)
                best, stuck = base, 0
                note = ("Several attempts with the same approach failed, so the files are back in "
                        "their original state. Solve the task in a different way.")
        branch = f"servan/{task.id}" if best.commit != base.commit else ""
        if branch:
            workspace.keep(branch, best.commit)
        return TaskResult(task, False, self._attempts, usage, (), best.verdict.output or note,
                          branch)

    def _review(self, workspace: Workspace, assignment: Assignment) -> Usage:
        """One look at the task once the check passes. Changes stay only if it still does."""
        workspace.commit(f"[{assignment.task.id}] check passes")
        good = workspace.head()
        report = self._engine.review(assignment, workspace.path)
        self._enforce(workspace, assignment)
        if workspace.changed_files() and not self._judge(workspace).passed:
            workspace.reset(good)
        return report.usage

    def _write_tests(self, workspace: Workspace, task: Task, before: Verdict) -> Usage:
        """Commit tests that fail now. Without any, the task goes ahead unproven."""
        usage, note = Usage(), ""
        start = workspace.head()

        def may_write(rel: str) -> bool:
            return self._policy.allows(Role.TESTER, rel)

        for _ in range(TESTER_TRIES):
            workspace.reset(start)
            assignment = Assignment(Role.TESTER, task, self._check, before, may_write, note)
            report = self._engine.work(assignment, workspace.path)
            usage += report.usage
            self._enforce(workspace, assignment)
            if not workspace.changed_files():
                note = report.problem or "It added no test files."
            elif self._judge(workspace).passed:
                note = "The new tests already pass, so they do not test the task."
            else:
                workspace.commit(f"[{task.id}] Tests: {task.title}")
                return usage
        _log.warning("%s: no failing test. %s", task.id, note)
        workspace.reset(start)
        return usage

    def _enforce(self, workspace: Workspace, assignment: Assignment) -> list[str]:
        """Undo what the role may not write, whichever way the engine wrote it."""
        refused = [rel for rel in workspace.changed_files() if not assignment.may_write(rel)]
        workspace.restore(refused)
        self._audit.refuse(assignment.task.id, assignment.role, refused)
        return refused

    def _judge(self, workspace: Workspace) -> Verdict:
        try:
            self._runner.run("sh", "-c", self._check, cwd=workspace.path,
                             timeout=self._settings.timeout_minutes * 60)
        except MissingToolError:
            raise
        except ProcessError as exc:
            return read_failure(exc.output or str(exc))
        return Verdict(passed=True)


def _refusal(refused: list[str]) -> str:
    return (f"Your changes to {', '.join(refused)} were undone because you may not write there."
            if refused else "")


def _undone(verdict: Verdict, best: Verdict) -> str:
    text = (f"Your last change was undone: only {verdict.passing} tests passed with it, "
            f"{best.passing} pass without it.")
    if verdict.failures:
        lines = [line for line in verdict.failures[0].text.splitlines() if line.startswith("E ")]
        text += f" It broke `{verdict.failures[0].test}`" + (f": {lines[0][2:].strip()}" if lines
                                                            else ".")
    return text


def _describe(verdict: Verdict) -> str:
    if verdict.passed:
        return "passed"
    return f"failed, {verdict.passing} tests pass, {len(verdict.failures)} reported failures"
