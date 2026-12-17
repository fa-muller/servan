"""Doubles for servan's own protocols."""
from datetime import UTC, datetime

from servan.ledger import TaskLedger
from servan.observability import SessionSource


class FixedClock:
    def __init__(self, moment=datetime(2026, 8, 7, 8, 57, tzinfo=UTC)):
        self._moment = moment

    def now(self):
        return self._moment


class RecordingRunner:
    """Records commands and succeeds without running anything."""

    def __init__(self):
        self.calls = []

    def run(self, *argv, cwd=None, **_):
        self.calls.append((argv, cwd))
        return ""

    @property
    def commands(self):
        return [argv for argv, _ in self.calls]


class FakeLedger(TaskLedger):
    def __init__(self, tasks=(), ready=()):
        self._tasks, self._ready = list(tasks), list(ready)
        self.notes = []
        self.log = []

    def tasks(self):
        return self._tasks

    def ready(self):
        return self._ready

    def claim(self, task_id):
        self.log.append(("claim", task_id))

    def release(self, task_id):
        self.log.append(("release", task_id))

    def close(self, task_id, reason):
        self.log.append(("close", task_id))
        self._ready = [task for task in self._ready if task.id != task_id]

    def block(self, task_id, note):
        self.log.append(("block", task_id))
        self.notes.append((task_id, note))
        self._ready = [task for task in self._ready if task.id != task_id]

    def annotate(self, task_id, note):
        self.notes.append((task_id, note))


class FakeSource(SessionSource):
    def __init__(self, sessions):
        self.current = list(sessions)

    def sessions(self):
        return self.current
