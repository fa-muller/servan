"""The engine for capable models: a coding agent works with its own tools."""
from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from ..agents import AgentError, CodingAgent
from ..errors import ConfigError
from ..governance import AccessPolicy, Role
from ..llm import Usage
from .base import Assignment, Engine, EngineReport

OUTPUT_LIMIT = 6_000


class AgentEngine(Engine):
    default_attempts: ClassVar[int] = 3

    def __init__(self, agent: CodingAgent, policy: AccessPolicy, timeout: float) -> None:
        if policy.confidential_patterns:
            raise ConfigError("an agent with a shell can read any file, so servan cannot keep "
                              'confidential files from it; use [run] engine = "direct"')
        self._agent = agent
        self._policy = policy
        self._timeout = timeout

    def model_name(self, role: str) -> str:
        return self._policy.model(role).qualified_id

    def review(self, assignment: Assignment, root: Path) -> EngineReport:
        """A coding agent has read the task and run the check itself."""
        return EngineReport(Usage())

    def reconsider(self, assignment: Assignment, root: Path) -> EngineReport:
        return self._run(_reconsider(assignment), assignment, root)

    def work(self, assignment: Assignment, root: Path) -> EngineReport:
        prompt = _tester(assignment) if assignment.role == Role.TESTER else _engineer(assignment)
        return self._run(prompt, assignment, root)

    def _run(self, prompt: str, assignment: Assignment, root: Path) -> EngineReport:
        try:
            reply = self._agent.work(prompt, root, self._policy.model(assignment.role),
                                     assignment.role, self._timeout)
        except AgentError as exc:
            return EngineReport(Usage(), str(exc))
        return EngineReport(reply.usage)


def _reconsider(assignment: Assignment) -> str:
    return (f"You wrote tests for this task.\n\n{_task(assignment)}\n\nSeveral attempts to "
            f"implement it did not satisfy them:\n```\n{assignment.verdict.output[-OUTPUT_LIMIT:]}"
            "\n```\n\nCheck the failing tests against the wording of the task. Correct an expected "
            "value that is wrong and delete a test that no sentence demands. If the tests are "
            "right, change nothing. Do not touch the implementation and do not commit.")


def _tester(assignment: Assignment) -> str:
    text = ("Write the tests for this task before anybody implements it.\n\n"
            f"{_task(assignment)}\n\nThe project is checked with `{assignment.check}`, and it "
            "passes at the moment. Add tests that fail until the task is done and that follow "
            "from the task's wording alone. Cover the edge cases it mentions. Test behaviour "
            "through the interface the task names, not details it leaves open. Change test files "
            "only and do not commit.")
    return f"{text}\n\nYour last attempt: {assignment.note}" if assignment.note else text


def _engineer(assignment: Assignment) -> str:
    text = (f"Implement this task completely.\n\n{_task(assignment)}\n\n"
            f"You are done when `{assignment.check}` passes. Run it yourself before you finish. "
            "The tests may not cover everything the task asks for, so work from the task and "
            "treat the tests as a minimum. Existing test files are restored before your work is "
            "judged, so changing them has no effect. Do not commit.")
    if not assignment.touched and not assignment.note:
        return text
    if assignment.note:
        text += f"\n\nAbout the last attempt: {assignment.note}"
    output = assignment.verdict.output
    if len(output) > OUTPUT_LIMIT:
        output = f"[...]\n{output[-OUTPUT_LIMIT:]}"
    return (f"{text}\n\nAn earlier attempt is in the working tree and does not pass yet. Find the "
            "cause before you change anything; start over if the approach is wrong.\n\n"
            f"Output of `{assignment.check}`:\n```\n{output}\n```")


def _task(assignment: Assignment) -> str:
    return f"<task>\n{assignment.task.title}\n\n{assignment.task.body}\n</task>"
