"""A point-in-time view of the ledger. Dashboards read the JSON form."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from ..ledger.base import TaskRecord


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
        payload = {
            "generated": self.generated.isoformat(),
            "sections": {
                section.key: [
                    {"id": r.id, "title": r.title, "status": r.status, "priority": r.priority}
                    for r in section.records
                ]
                for section in self.sections
            },
        }
        return json.dumps(payload, indent=2) + "\n"
