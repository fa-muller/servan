"""A point-in-time view of the ledger. Dashboards read the JSON form."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from ..ledger.task_record import TaskRecord


@dataclass(frozen=True, slots=True)
class Section:
    key: str
    title: str
    records: tuple[TaskRecord, ...]


@dataclass(frozen=True, slots=True)
class StatusSnapshot:
    generated: datetime
    sections: tuple[Section, ...]

    def to_json(self) -> str:
        document = _Document(
            generated=self.generated.isoformat(),
            sections={section.key: [_Task.model_validate(record) for record in section.records]
                      for section in self.sections})
        return json.dumps(document.model_dump(), indent=2) + "\n"


class _Task(BaseModel):
    """The part of a task that dashboards get."""
    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: str
    title: str
    status: str
    priority: int | None


class _Document(BaseModel):
    model_config = ConfigDict(frozen=True)

    generated: str
    sections: dict[str, list[_Task]]
