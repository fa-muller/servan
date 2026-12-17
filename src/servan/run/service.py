"""Feeds tasks to the loop and records what became of them."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path

from ..abstractions import ProcessRunner
from ..errors import ConfigError, ServanError
from ..ledger.base import TaskLedger, TaskRecord
from ..tasks import Task
from .history import RunHistory
from .loop import TaskLoop
from .result import TaskResult
from .workspace import Workspace

BACKLOG_PRIORITY = 4
NOTE_LIMIT = 4_000


class RunService:
    def __init__(self, loop: TaskLoop, runner: ProcessRunner, history: RunHistory) -> None:
        self._loop = loop
        self._runner = runner
        self._history = history

    def run(self, root: Path, tasks: Iterable[Task],
            ledger: TaskLedger | None = None) -> Iterator[TaskResult]:
        """Yield each result as soon as its commits are on the user's branch."""
        with Workspace(root, self._runner) as workspace:
            self._loop.prepare(workspace)
            for task in tasks:
                if ledger:
                    ledger.claim(task.id)
                try:
                    result = self._loop.run(workspace, task)
                except ServanError:
                    if ledger:
                        ledger.release(task.id)
                    raise
                if result.passed:
                    workspace.land()
                self._history.add(result)
                if ledger:
                    _record(ledger, result)
                yield result


def ready_tasks(ledger: TaskLedger) -> Iterator[Task]:
    """The queue, read again after each task because finishing one can unblock others."""
    while True:
        # Priority 4 is the idea backlog, and an epic is done through its children.
        candidates = [record for record in ledger.ready()
                      if record.priority != BACKLOG_PRIORITY and record.issue_type != "epic"]
        if not candidates:
            return
        yield Task.from_record(min(candidates, key=_order))


def find_task(ledger: TaskLedger, task_id: str) -> Task:
    for record in ledger.tasks():
        if record.id == task_id:
            return Task.from_record(record)
    raise ConfigError(f"no task '{task_id}' in the ledger")


def _order(record: TaskRecord) -> tuple[int, str]:
    return (BACKLOG_PRIORITY if record.priority is None else record.priority, record.id)


def _record(ledger: TaskLedger, result: TaskResult) -> None:
    if result.passed:
        ledger.close(result.task.id, f"servan run: {result.summary}")
    else:
        ledger.block(result.task.id,
                     f"servan run: {result.summary}. Last output:\n{result.failure[-NOTE_LIMIT:]}")
