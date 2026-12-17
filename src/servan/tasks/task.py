"""A unit of work for the loop."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..ledger.base import TaskRecord


@dataclass(frozen=True, slots=True)
class Task:
    id: str
    title: str
    body: str

    @classmethod
    def from_record(cls, record: TaskRecord) -> Task:
        parts = [record.description]
        if record.acceptance_criteria:
            parts.append(f"Acceptance criteria:\n{record.acceptance_criteria}")
        return cls(record.id, record.title, "\n\n".join(part for part in parts if part))

    @classmethod
    def from_file(cls, path: Path) -> Task:
        body = path.read_text(encoding="utf-8").strip()
        title = body.partition("\n")[0].lstrip("# ").strip() if body else path.stem
        return cls(path.stem, title, body)
