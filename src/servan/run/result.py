"""What became of a task."""
from __future__ import annotations

from dataclasses import dataclass

from ..llm import Usage
from ..tasks import Task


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
