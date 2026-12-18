"""Doubles for servan's own protocols."""
import json
from datetime import UTC, datetime

from servan.ledger import TaskLedger
from servan.observability import SessionSource


class FixedClock:
    """Always the same moment. Sleeping is recorded and takes no time."""

    def __init__(self, moment=datetime(2026, 8, 7, 8, 57, tzinfo=UTC)):
        self._moment = moment
        self.sleeps = []

    def now(self):
        return self._moment

    def sleep(self, seconds):
        self.sleeps.append(seconds)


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


class Replies:
    """A runner that answers each command with the next reply, or raises it."""

    def __init__(self, *replies):
        self._replies = list(replies)
        self.calls = []

    def run(self, *argv, cwd=None, stdin="", timeout=None):
        self.calls.append((argv, stdin))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def events(*texts, error=None):
    """What `opencode run --format json` prints for an agent that says `texts`."""
    step = {"type": "step_finish", "part": {"cost": 0.25, "tokens": {
        "input": 300, "output": 5, "reasoning": 2, "cache": {"read": 600, "write": 10}}}}
    lines = ["a plugin says hello"]
    for text in texts:
        lines += [json.dumps({"type": "text", "part": {"text": text}}), json.dumps(step)]
    if error:
        lines.append(json.dumps({"type": "error", "error": {"data": {"message": error}}}))
    return "\n".join(lines)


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
