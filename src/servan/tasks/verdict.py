"""What the project's check says, in a form the loop can compare."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Failure:
    """One failing test and what the runner printed about it."""
    test: str
    text: str


@dataclass(frozen=True, slots=True)
class Verdict:
    passed: bool
    output: str = ""
    passing: int | None = None
    failures: tuple[Failure, ...] = ()

    def worse_than(self, other: Verdict) -> bool:
        """Fewer tests pass, or the check printed no count where the other one did.

        A check that timed out or crashed has no count. A suite that no longer loads counts as
        zero, and nothing is worse than a check that passed.
        """
        if self.passed or other.passed:
            return other.passed and not self.passed
        if self.passing is None or other.passing is None:
            return self.passing is None and other.passing is not None
        return self.passing < other.passing
