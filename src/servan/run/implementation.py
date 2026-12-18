"""The attempts to make a failing check pass, and what is learned between them."""
from __future__ import annotations

from dataclasses import dataclass, replace

from ..context import changed_definitions
from ..engines import Assignment, Engine, EngineReport
from ..governance import AccessPolicy, Role
from ..llm import Usage
from ..logging_setup import get_logger
from ..tasks import Task, Verdict
from .confidential import ConfidentialData
from .judge import Judge
from .record import TaskRecorder
from .result import TaskResult
from .workspace import Workspace

_log = get_logger("run.implementation")

DOUBT_TESTS_AFTER = 2
START_OVER_AFTER = 4


@dataclass(frozen=True, slots=True)
class _State:
    """A commit in the worktree and what the check says about it."""
    commit: str
    verdict: Verdict


class Implementation:
    """Keeps the best state so far. An attempt can improve it but never make it worse."""

    def __init__(self, task: Task, check: str, workspace: Workspace, engine: Engine, judge: Judge,
                 policy: AccessPolicy, data: ConfidentialData, recorder: TaskRecorder,
                 before: Verdict, own_tests: frozenset[str], review: bool) -> None:
        self._task = task
        self._public = data.for_the_record(task)
        self._check = check
        self._workspace = workspace
        self._engine = engine
        self._judge = judge
        self._policy = policy
        self._data = data
        self._recorder = recorder
        self._own_tests = own_tests
        self._with_review = review
        self._tests = frozenset(workspace.test_files())
        self._base = self._best = _State(workspace.head(), before)
        self._proof = tuple(failure.test for failure in before.failures) or (
            () if before.passed else ("the check as a whole",))
        self._usage = Usage()
        self._revised: tuple[str, ...] = ()
        self._note = ""
        self._stuck = 0

    def run(self, attempts: int) -> TaskResult:
        for attempt in range(1, attempts + 1):
            if self._attempt(attempt):
                return self._finish(attempt)
            if self._stuck == DOUBT_TESTS_AFTER and self._own_tests and not self._revised:
                self._doubt_tests()
                if self._best.verdict.passed:
                    return self._finish(attempt)
            if self._stuck >= START_OVER_AFTER and self._best.commit != self._base.commit:
                self._start_over()
        return self._give_up(attempts)

    def _attempt(self, number: int) -> bool:
        """Whether the check passes now."""
        assignment = self._assignment()
        report = self._engine.work(assignment, self._workspace.path)
        self._usage += report.usage
        self._judge.note_refusals(assignment, report.refused)
        refused = self._judge.enforce(assignment)
        if not self._workspace.changed_files():
            self._note = report.problem or refused or "No file was changed."
            self._stuck += 1
            _log.info("%s attempt %d: no change, %s", self._task.id, number, self._note)
            return False
        verdict = self._judge.verdict()
        _log.info("%s attempt %d: %s", self._task.id, number, _describe(verdict))
        self._stuck = 0 if self._best.verdict.worse_than(verdict) else self._stuck + 1
        if verdict.worse_than(self._best.verdict):
            self._workspace.reset(self._best.commit)
            self._note = _undone(verdict, self._best.verdict)
        else:
            self._workspace.commit(f"[{self._task.id}] attempt {number}")
            self._best = _State(self._workspace.head(), verdict)
            self._note = refused
        return verdict.passed

    def _finish(self, attempts: int) -> TaskResult:
        if self._with_review:
            self._review()
        self._recorder.record(self._workspace, self._public, self._base.commit, self._proof,
                              attempts, self._engine.model_name(self._task.role),
                              tuple(dict.fromkeys(self._judge.refused)), self._revised)
        self._workspace.amend_since(self._base.commit, f"[{self._task.id}] {self._public.title}")
        return TaskResult(self._task, True, attempts, self._usage, self._proof)

    def _review(self) -> None:
        """Another look at the task. Changes stay only if the check still passes."""
        assignment = self._assignment()
        self._usage += self._engine.review(assignment, self._workspace.path).usage
        self._judge.enforce(assignment)
        if self._workspace.changed_files() and not self._judge.verdict().passed:
            self._workspace.reset(self._best.commit)

    def _doubt_tests(self) -> None:
        """The tester may correct its own tests. Tests that came with the project stand."""
        assignment = replace(self._assignment(), role=Role.TESTER,
                             may_write=self._own_tests.__contains__,
                             access=self._data.access(Role.TESTER))
        report: EngineReport = self._engine.reconsider(assignment, self._workspace.path)
        self._usage += report.usage
        self._judge.enforce(assignment)
        if not self._workspace.changed_files():
            return
        verdict = self._judge.verdict()
        if verdict.worse_than(self._best.verdict) or self._passing_tests_changed():
            self._workspace.reset(self._best.commit)
            return
        self._revised = tuple(failure.test for failure in self._best.verdict.failures)
        _log.info("%s: the tester revised %s", self._task.id, ", ".join(self._revised))
        self._workspace.commit(f"[{self._task.id}] Tests revised")
        self._best = _State(self._workspace.head(), verdict)
        self._stuck, self._note = 0, ""
        self._move_tests_into_base()

    def _passing_tests_changed(self) -> bool:
        """Only the failing tests are in doubt. Python files are compared test by test."""
        failing = {failure.test.partition("[")[0] for failure in self._best.verdict.failures}
        for rel in self._own_tests:
            old, new = self._workspace.read_at(self._best.commit, rel), self._workspace.read(rel)
            if rel.endswith(".py") and changed_definitions(old or "", new or "") - failing:
                return True
        return False

    def _move_tests_into_base(self) -> None:
        """So that a fresh start does not bring the wrong tests back."""
        tests = {rel: self._workspace.read(rel) for rel in self._own_tests}
        self._workspace.reset(self._base.commit)
        for rel, content in tests.items():
            if content is None:
                self._workspace.delete(rel)
            else:
                self._workspace.write(rel, content)
        self._workspace.commit(f"[{self._task.id}] Tests corrected: {self._public.title}")
        self._base = _State(self._workspace.head(), self._judge.verdict())
        self._workspace.reset(self._best.commit)

    def _start_over(self) -> None:
        self._workspace.reset(self._base.commit)
        self._best, self._stuck = self._base, 0
        self._note = ("Several attempts with the same approach failed, so the files are back in "
                      "their original state. Solve the task in a different way.")

    def _give_up(self, attempts: int) -> TaskResult:
        branch = ""
        if self._best.commit != self._base.commit:
            branch = f"servan/{self._task.slug}"
            self._workspace.keep(branch, self._best.commit)
        return TaskResult(self._task, False, attempts, self._usage,
                          failure=self._best.verdict.output or self._note, branch=branch)

    def _assignment(self) -> Assignment:
        role = self._task.role
        return Assignment(role, self._task, self._check, self._best.verdict,
                          lambda rel: self._policy.may_write(role, rel, self._tests),
                          self._note, tuple(self._workspace.changed_since(self._base.commit)),
                          self._stuck, self._data.access(role))


def _undone(verdict: Verdict, best: Verdict) -> str:
    with_it = ("the check gave no result" if verdict.passing is None
               else f"only {verdict.passing} tests passed")
    without = "it passes" if best.passed else f"{best.passing} pass"
    text = f"Your last change was undone: {with_it} with it, {without} without it."
    if verdict.failures:
        lines = [line for line in verdict.failures[0].text.splitlines() if line.startswith("E ")]
        text += f" It broke `{verdict.failures[0].test}`" + (f": {lines[0][2:].strip()}" if lines
                                                            else ".")
    return text


def _describe(verdict: Verdict) -> str:
    if verdict.passed:
        return "passed"
    passing = "no count of passing tests" if verdict.passing is None else (
        f"{verdict.passing} tests pass")
    return f"failed, {passing}, {len(verdict.failures)} reported failures"
