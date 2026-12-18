"""Publishes the task ledger as a wiki page or as JSON."""
from __future__ import annotations

import pathlib
from collections.abc import Iterable
from datetime import UTC, datetime

from ..abstractions import Clock
from ..files import write_text
from ..ledger.base import TaskLedger, TaskRecord, TaskStatus
from .snapshot import Section, StatusSnapshot

SECTION_LIMIT = 20
BACKLOG_PRIORITY = 4


class StatusService:
    def __init__(self, ledger: TaskLedger, clock: Clock) -> None:
        self._ledger = ledger
        self._clock = clock

    def collect(self) -> StatusSnapshot:
        tasks = self._ledger.tasks()
        closed = [task for task in tasks if task.status == TaskStatus.CLOSED]
        pending = [task for task in tasks if task.status != TaskStatus.CLOSED]
        return StatusSnapshot(generated=self._clock.now(), sections=(
            Section("backlog", f"Backlog (p{BACKLOG_PRIORITY})",
                    _by_priority(t for t in pending if t.priority == BACKLOG_PRIORITY)),
            Section("ready", "Ready", _by_priority(self._ledger.ready())),
            Section("in_flight", "In flight",
                    _by_priority(t for t in pending if t.status == TaskStatus.IN_PROGRESS)),
            Section("closed", "Recently closed", _latest_closed(closed)),
        ))

    def write(self, root: pathlib.Path) -> pathlib.Path:
        snapshot = self.collect()
        lines = [
            "---",
            "type: status",
            "title: Status",
            f"timestamp: {snapshot.generated:%Y-%m-%d}",
            "status: current",
            "---",
            "",
            "# Status",
            "",
            f"_generated {snapshot.generated:%Y-%m-%d %H:%M UTC} from `bd`, do not edit_",
            "",
        ]
        for section in snapshot.sections:
            lines += [f"## {section.title}", "", "```"]
            lines += [_line(record) for record in section.records]
            lines += ["```", ""]
        target = root / "wiki" / "status.md"
        write_text(target, "\n".join(lines))
        return target


def _by_priority(records: Iterable[TaskRecord]) -> tuple[TaskRecord, ...]:
    def key(record: TaskRecord) -> tuple[int, str]:
        return (BACKLOG_PRIORITY if record.priority is None else record.priority, record.id)
    return tuple(sorted(records, key=key)[:SECTION_LIMIT])


def _latest_closed(records: Iterable[TaskRecord]) -> tuple[TaskRecord, ...]:
    def key(record: TaskRecord) -> tuple[datetime, str]:
        return (record.closed_at or datetime.min.replace(tzinfo=UTC), record.id)
    return tuple(sorted(records, key=key, reverse=True)[:SECTION_LIMIT])


def _line(record: TaskRecord) -> str:
    priority = "p-" if record.priority is None else f"p{record.priority}"
    return f"{record.id}  {priority}  {record.status}  {record.title}".rstrip()
