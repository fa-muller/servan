"""One task as the ledger reports it."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, JsonValue


class TaskStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    CLOSED = "closed"


class TaskRecord(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    title: str = ""
    description: str = ""
    acceptance_criteria: str = ""
    issue_type: str = "task"
    labels: tuple[str, ...] = ()
    metadata: dict[str, JsonValue] = {}
    status: str = ""
    priority: int | None = None
    closed_at: datetime | None = None
