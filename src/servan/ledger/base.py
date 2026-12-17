"""The task ledger as servan sees it."""
from __future__ import annotations

import abc
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from ..errors import ServanError


class LedgerError(ServanError):
    """The ledger backend is missing or refused a command."""
    exit_code = 2


class TaskStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    CLOSED = "closed"


class TaskRecord(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    title: str = ""
    status: str = ""
    priority: int | None = None
    closed_at: datetime | None = None


class TaskLedger(abc.ABC):
    @abc.abstractmethod
    def tasks(self) -> list[TaskRecord]:
        """Every task, whatever its status."""

    @abc.abstractmethod
    def ready(self) -> list[TaskRecord]:
        """Open tasks with no unresolved blockers."""

    @abc.abstractmethod
    def annotate(self, task_id: str, note: str) -> None:
        """Append a note to a task, keeping earlier notes."""
