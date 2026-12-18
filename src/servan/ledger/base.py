"""The task ledger as servan sees it."""
from __future__ import annotations

import abc

from ..errors import ServanError
from .task_record import TaskRecord


class LedgerError(ServanError):
    """The ledger backend is missing or refused a command."""
    exit_code = 2


class TaskLedger(abc.ABC):
    @abc.abstractmethod
    def tasks(self) -> list[TaskRecord]:
        """Every task, whatever its status."""

    @abc.abstractmethod
    def ready(self) -> list[TaskRecord]:
        """Open tasks with no unresolved blockers."""

    @abc.abstractmethod
    def claim(self, task_id: str) -> None:
        """Mark a task as being worked on."""

    @abc.abstractmethod
    def release(self, task_id: str) -> None:
        """Give a claimed task back to the queue."""

    @abc.abstractmethod
    def close(self, task_id: str, reason: str) -> None: ...

    @abc.abstractmethod
    def block(self, task_id: str, note: str) -> None:
        """Take a task out of the ready queue until a human has looked at it."""

    @abc.abstractmethod
    def annotate(self, task_id: str, note: str) -> None:
        """Append a note to a task, keeping earlier notes."""
