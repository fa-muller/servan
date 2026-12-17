"""What can do the work of one attempt."""
from __future__ import annotations

import abc
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from ..governance import Access
from ..llm import Usage
from ..tasks import Task, Verdict


@dataclass(frozen=True, slots=True)
class Assignment:
    """One attempt.

    `verdict` is the current state, `note` what became of the last attempt, and `stuck` how many
    attempts in a row brought no progress.
    """
    role: str
    task: Task
    check: str
    verdict: Verdict
    may_write: Callable[[str], bool]
    note: str = ""
    touched: tuple[str, ...] = ()
    stuck: int = 0
    access: Access = field(default_factory=Access)


@dataclass(frozen=True, slots=True)
class EngineReport:
    """`problem` says why nothing usable came back, in words the next attempt can use.

    `refused` are paths the engine did not write because the role may not.
    """
    usage: Usage
    problem: str = ""
    refused: tuple[str, ...] = ()


class Engine(abc.ABC):
    default_attempts: ClassVar[int]

    @abc.abstractmethod
    def model_name(self, role: str) -> str:
        """For the record of a task."""

    @abc.abstractmethod
    def review(self, assignment: Assignment, root: Path) -> EngineReport:
        """The check passes. Change what the task asks for and the work still lacks, if anything."""

    @abc.abstractmethod
    def reconsider(self, assignment: Assignment, root: Path) -> EngineReport:
        """The tester's own test keeps failing. Correct it if the task does not support it."""

    @abc.abstractmethod
    def work(self, assignment: Assignment, root: Path) -> EngineReport:
        """Change files under `root`. Whether that was any good is decided elsewhere."""
